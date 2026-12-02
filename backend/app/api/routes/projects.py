"""Project endpoints: upload, status, plan generation, gaps."""

from __future__ import annotations

import logging
import shutil
from pathlib import Path
from typing import Any

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse
from sqlalchemy import text
from sqlmodel import Session, select

from app.core.config import settings
from app.core.db import engine, get_db
from app.crud import projects as crud
from app.models import Chapter, KnowledgeGap, Project
from app.services import settings as settings_service
from app.schemas import (
    GapCreate,
    GapUpdate,
    KnowledgeGapOut,
    PlanOut,
    PlanRequest,
    PlanSessionOut,
    ProjectBrief,
    ProjectDetail,
)
from app.services import planner

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/projects", tags=["projects"])

ALLOWED_SUFFIXES = {".pdf"}
MAX_UPLOAD_BYTES = 100 * 1024 * 1024


def _project_or_404(db: Session, project_id: int) -> Project:
    project = crud.get_project(db, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail=f"Project {project_id} not found")
    return project


def _image_url(project_id: int, filename: str) -> str:
    return f"{settings.media_base_url}/{project_id}/{filename}"


def _chapter_out(chapter: Chapter) -> dict[str, Any]:
    return {
        "id": chapter.id,
        "project_id": chapter.project_id,
        "index": chapter.index,
        "title": chapter.title,
        "start_page": chapter.start_page,
        "end_page": chapter.end_page,
        "text": chapter.text,
        "headings": chapter.headings,
        "learning_objectives": chapter.learning_objectives,
    }


def _gap_out(gap: KnowledgeGap, chapter_titles: dict[int, str]) -> KnowledgeGapOut:
    return KnowledgeGapOut(
        id=gap.id or 0,
        project_id=gap.project_id,
        chapter_id=gap.chapter_id,
        session_id=gap.session_id,
        text=gap.text,
        detail=gap.detail,
        source=gap.source,
        resolved=gap.resolved,
        created_at=gap.created_at,
        chapter_title=chapter_titles.get(gap.chapter_id or 0),
    )


@router.post("", response_model=ProjectBrief, status_code=status.HTTP_201_CREATED)
async def create_project(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    title: str | None = Form(default=None),
    extractor: str | None = Form(default=None),
    device: str | None = Form(default=None),
    model_path: str | None = Form(default=None),
    db: Session = Depends(get_db),
) -> ProjectBrief:
    """Upload a PDF and start parsing it in the background.

    The optional form fields override the extraction settings for this
    document only, which is what the advanced upload panel sends.
    """
    filename = file.filename or "document.pdf"
    suffix = Path(filename).suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        raise HTTPException(
            status_code=415, detail=f"Unsupported file type '{suffix}'. Only PDF is supported."
        )

    payload = await file.read()
    if not payload:
        raise HTTPException(status_code=400, detail="Uploaded file is empty")
    if len(payload) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"File too large (max {MAX_UPLOAD_BYTES // (1024 * 1024)} MB)",
        )

    project = crud.create_project(
        db,
        title=(title or "").strip() or Path(filename).stem,
        source_filename=filename,
        stored_filename=f"pending-{project_stored_name(filename)}",
    )

    from app.services import project_files
    from app.services.ingest import ingest_project

    # Keep the original in the project's own folder so it can be viewed later.
    uploads = settings.upload_dir / f"project-{project.id}-{_safe_name(filename)}"
    uploads.write_bytes(payload)
    project.stored_filename = uploads.name
    db.add(project)
    db.commit()

    original = project_files.store_original(project.id, uploads, filename)

    # Per-document extraction overrides, if the advanced panel supplied them.
    overrides: dict[str, object] = {}
    if extractor:
        overrides["extractor"] = extractor
    if device:
        overrides["extractor_device"] = device
    if model_path is not None:
        overrides["extractor_model_path"] = model_path
    if overrides:
        settings_service.save_settings(db, overrides)

    # Parsing runs in the background so the upload response returns immediately.
    background_tasks.add_task(ingest_project, project.id, original)
    db.refresh(project)
    return ProjectBrief.model_validate(project)


def project_stored_name(filename: str) -> str:
    return _safe_name(filename)


def _safe_name(filename: str) -> str:
    safe = Path(filename).name.replace(" ", "_")
    return "".join(ch for ch in safe if ch.isalnum() or ch in "._-") or "document.pdf"


@router.get("", response_model=list[ProjectBrief])
def list_projects(db: Session = Depends(get_db)) -> list[ProjectBrief]:
    return [ProjectBrief.model_validate(p) for p in crud.list_projects(db)]


@router.get("/{project_id}", response_model=ProjectDetail)
def get_project(project_id: int, db: Session = Depends(get_db)) -> ProjectDetail:
    project = _project_or_404(db, project_id)
    chapters = crud.list_chapters(db, project_id)
    images = crud.list_images(db, project_id)
    plan = crud.get_latest_plan(db, project_id)
    plan_sessions = crud.list_plan_sessions(db, plan.id) if plan else []
    reading_sessions = crud.list_reading_sessions(db, project_id)
    gaps = crud.list_gaps(db, project_id)
    chapter_titles = {c.id: c.title for c in chapters if c.id is not None}

    plan_out = None
    if plan is not None:
        plan_out = PlanOut(
            id=plan.id or 0,
            project_id=plan.project_id,
            chunk_size=plan.chunk_size,
            model=plan.model,
            created_at=plan.created_at,
            sessions=[
                PlanSessionOut(
                    id=ps.id or 0,
                    order=ps.order,
                    title=ps.title,
                    chapter_indexes=ps.chapter_indexes,
                    chapter_ids=ps.chapter_ids,
                    page_start=ps.page_start,
                    page_end=ps.page_end,
                    estimated_minutes=ps.estimated_minutes,
                    objectives=ps.objectives,
                )
                for ps in plan_sessions
            ],
        )

    from app.schemas import ChapterOut, ImageOut, ReadingSessionOut

    return ProjectDetail(
        id=project.id or 0,
        title=project.title,
        source_filename=project.source_filename,
        status=project.status,
        error=project.error,
        page_count=project.page_count,
        indexed_chunks=project.indexed_chunks,
        indexed_at=project.indexed_at,
        created_at=project.created_at,
        outline=project.outline or [],
        chapters=[
            ChapterOut(**_chapter_out(c)) for c in chapters
        ],
        images=[
            ImageOut(
                id=img.id or 0,
                project_id=img.project_id,
                chapter_id=img.chapter_id,
                page_number=img.page_number,
                bbox=img.bbox,
                path=img.path,
                url=_image_url(project_id, img.path),
                caption=img.caption,
            )
            for img in images
        ],
        plan=plan_out,
        sessions=[
            ReadingSessionOut.model_validate(s) for s in reading_sessions
        ],
        gaps=[_gap_out(g, chapter_titles) for g in gaps],
    )


@router.delete(
    "/{project_id}", status_code=status.HTTP_204_NO_CONTENT, response_model=None
)
def delete_project(project_id: int, db: Session = Depends(get_db)) -> None:
    project = _project_or_404(db, project_id)
    media_dir = settings.media_root / str(project_id)
    if media_dir.exists():
        shutil.rmtree(media_dir, ignore_errors=True)

    from app.services import project_files

    project_folder = project_files.project_dir(project_id)
    if project_folder.exists():
        shutil.rmtree(project_folder, ignore_errors=True)

    upload = settings.upload_dir / project.stored_filename
    if upload.exists():
        upload.unlink(missing_ok=True)

    # The child rows have to go first: they point at the project.  The
    # deletes are issued in dependency order on their own connection, because
    # the ORM's unit of work sorts them by table and the foreign keys
    # cross-reference.
    from sqlalchemy import text

    statements = [
        "DELETE FROM socratic_messages WHERE session_id IN "
        "(SELECT id FROM reading_sessions WHERE project_id = :pid)",
        "DELETE FROM knowledge_gaps WHERE project_id = :pid",
        "DELETE FROM reading_sessions WHERE project_id = :pid",
        "DELETE FROM plan_sessions WHERE project_id = :pid",
        "DELETE FROM learning_plans WHERE project_id = :pid",
        "DELETE FROM images WHERE project_id = :pid",
        "DELETE FROM chapters WHERE project_id = :pid",
        "DELETE FROM projects WHERE id = :pid",
    ]

    with engine.begin() as connection:
        for statement in statements:
            connection.execute(text(statement), {"pid": project_id})

    try:
        from app.services import vectorstore

        vectorstore.delete_project(settings.storage_dir, project_id)
    except Exception:
        logger.debug("Could not drop the vector index", exc_info=True)


@router.get("/{project_id}/document")
def download_original(project_id: int, db: Session = Depends(get_db)) -> FileResponse:
    """The original PDF, for viewing next to the extracted text."""
    project = _project_or_404(db, project_id)
    from app.services import project_files

    original = project_files.project_dir(project_id) / "document.pdf"
    if not original.exists():
        raise HTTPException(
            status_code=404,
            detail="The original document is no longer on disk.",
        )
    return FileResponse(
        original,
        media_type="application/pdf",
        filename=f"{project.title or 'document'}.pdf",
    )


@router.get("/{project_id}/text")
def download_text(project_id: int, db: Session = Depends(get_db)) -> FileResponse:
    """The extracted text, as Markdown."""
    project = _project_or_404(db, project_id)
    from app.services import project_files

    extracted = project_files.project_text_dir(project_id) / "document.md"
    if not extracted.exists():
        raise HTTPException(
            status_code=404, detail="The extracted text is no longer on disk."
        )
    return FileResponse(
        extracted,
        media_type="text/markdown",
        filename=f"{project.title or 'document'}.md",
    )


@router.post("/{project_id}/reindex")
def reindex_project(project_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Rebuild the vector index for a project."""
    project = _project_or_404(db, project_id)
    chapters = crud.list_chapters(db, project_id)
    if not chapters:
        raise HTTPException(status_code=409, detail="Project has no parsed chapters")

    from app.services import vectorstore

    with Session(engine) as settings_db:
        row = settings_service.get_settings_row(settings_db)
        enabled = row.vector_search_enabled
        embedding_model = row.embedding_model

    if not enabled:
        return {"indexed": 0, "skipped": "vector search is disabled in the settings"}

    chunk_total = vectorstore.index_project(
        settings.storage_dir,
        project_id,
        [
            {
                "id": chapter.id,
                "index": chapter.index,
                "title": chapter.title,
                "start_page": chapter.start_page,
                "end_page": chapter.end_page,
                "text": chapter.text,
            }
            for chapter in chapters
        ],
        embedding_model=embedding_model,
    )

    from datetime import UTC, datetime

    # The row in the session may be stale, so the count is written with a
    # direct statement.
    db.execute(
        text(
            "UPDATE projects SET indexed_chunks = :chunks, indexed_at = :at "
            "WHERE id = :pid"
        ),
        {"chunks": chunk_total, "at": datetime.now(UTC), "pid": project_id},
    )
    db.commit()

    return {"indexed": chunk_total, "chapters": len(chapters)}


@router.post("/{project_id}/plan", response_model=PlanOut)
def generate_plan(
    project_id: int,
    payload: PlanRequest,
    db: Session = Depends(get_db),
) -> PlanOut:
    """Generate a learning plan from the document outline (no chapter text sent)."""
    project = _project_or_404(db, project_id)
    if project.status != "ready":
        raise HTTPException(
            status_code=409,
            detail=f"Project is '{project.status}', not ready for planning yet",
        )

    chapters = crud.list_chapters(db, project_id)
    if not chapters:
        raise HTTPException(status_code=409, detail="Project has no parsed chapters")

    try:
        plan, plan_sessions = planner.generate_plan(
            db,
            project,
            chapters,
            chunk_size=payload.chunk_size,
            pace=payload.pace,
        )
    except Exception as exc:
        logger.exception("Plan generation failed")
        raise HTTPException(status_code=502, detail=f"Plan generation failed: {exc}") from exc

    return PlanOut(
        id=plan.id or 0,
        project_id=plan.project_id,
        chunk_size=plan.chunk_size,
        model=plan.model,
        created_at=plan.created_at,
        sessions=[
            PlanSessionOut(
                id=ps.id or 0,
                order=ps.order,
                title=ps.title,
                chapter_indexes=ps.chapter_indexes,
                chapter_ids=ps.chapter_ids,
                page_start=ps.page_start,
                page_end=ps.page_end,
                estimated_minutes=ps.estimated_minutes,
                objectives=ps.objectives,
            )
            for ps in plan_sessions
        ],
    )


# --- Knowledge gaps -----------------------------------------------------
@router.get("/{project_id}/gaps", response_model=list[KnowledgeGapOut])
def list_gaps(project_id: int, db: Session = Depends(get_db)) -> list[KnowledgeGapOut]:
    _project_or_404(db, project_id)
    chapters = crud.list_chapters(db, project_id)
    titles = {c.id: c.title for c in chapters if c.id is not None}
    return [_gap_out(g, titles) for g in crud.list_gaps(db, project_id)]


@router.post("/{project_id}/gaps", response_model=KnowledgeGapOut, status_code=201)
def create_gap(
    project_id: int,
    payload: GapCreate,
    db: Session = Depends(get_db),
) -> KnowledgeGapOut:
    _project_or_404(db, project_id)
    gap = KnowledgeGap(
        project_id=project_id,
        chapter_id=payload.chapter_id,
        session_id=payload.session_id,
        text=payload.text.strip(),
        detail=payload.detail,
        source="manual",
    )
    db.add(gap)
    db.commit()
    db.refresh(gap)
    titles = {c.id: c.title for c in crud.list_chapters(db, project_id) if c.id is not None}
    return _gap_out(gap, titles)


@router.patch("/{project_id}/gaps/{gap_id}", response_model=KnowledgeGapOut)
def update_gap(
    project_id: int,
    gap_id: int,
    payload: GapUpdate,
    db: Session = Depends(get_db),
) -> KnowledgeGapOut:
    gap = db.get(KnowledgeGap, gap_id)
    if gap is None or gap.project_id != project_id:
        raise HTTPException(status_code=404, detail=f"Gap {gap_id} not found")
    if payload.resolved is not None:
        gap.resolved = payload.resolved
    if payload.text is not None:
        gap.text = payload.text.strip()
    if payload.detail is not None:
        gap.detail = payload.detail
    db.add(gap)
    db.commit()
    db.refresh(gap)
    titles = {c.id: c.title for c in crud.list_chapters(db, project_id) if c.id is not None}
    return _gap_out(gap, titles)


@router.delete(
    "/{project_id}/gaps/{gap_id}", status_code=204, response_model=None
)
def delete_gap(project_id: int, gap_id: int, db: Session = Depends(get_db)) -> None:
    gap = db.get(KnowledgeGap, gap_id)
    if gap is None or gap.project_id != project_id:
        raise HTTPException(status_code=404, detail=f"Gap {gap_id} not found")
    db.delete(gap)
    db.commit()
