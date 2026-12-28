"""Background ingestion: parse the uploaded PDF and persist chapters/images."""

from __future__ import annotations

import logging
import shutil
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

from sqlmodel import Session

from app.core.config import settings
from app.core.db import engine
from app.crud import projects as crud
from app.models import ImageAsset, Project
from app.services import parser
from app.services import project_files
from app.services import settings as settings_service

logger = logging.getLogger(__name__)


def ingest_project(project_id: int, pdf_path: Path, overrides: dict[str, str] | None = None) -> None:
    """Parse the PDF and update the project.  Safe to run in a background task."""
    with Session(engine) as db:
        project = db.get(Project, project_id)
        if project is None:
            logger.error("Project %s vanished before ingestion", project_id)
            return

        try:
            media_dir = settings.media_root / str(project_id)
            media_dir.mkdir(parents=True, exist_ok=True)
            project_media = project_files.project_media_dir(project_id)
            options = overrides or {}
            defaults = settings_service.extraction_config(db, options.get("extractor"))
            extraction_config = replace(defaults, **options)
            parsed, parser_name = parser.parse_pdf(
                pdf_path, media_dir, extraction_config
            )
        except Exception as exc:
            logger.exception("Parsing failed for project %s", project_id)
            project.status = "failed"
            project.error = f"Parsing failed: {exc}"
            db.add(project)
            db.commit()
            return

        try:
            chapters = parser.segment_chapters(parsed)
            stored_chapters = crud.replace_chapters(db, project_id, chapters)

            # Attach images to the chapter that contains their page.
            db.query(ImageAsset).filter(ImageAsset.project_id == project_id).delete()
            for image in parsed.images:
                chapter_id = None
                for chapter in stored_chapters:
                    if chapter.start_page <= image.page_number <= chapter.end_page:
                        chapter_id = chapter.id
                        break
                db.add(
                    ImageAsset(
                        project_id=project_id,
                        chapter_id=chapter_id,
                        page_number=image.page_number,
                        bbox=image.bbox,
                        path=image.path,
                        caption=image.caption,
                    )
                )

            project.page_count = parsed.page_count
            project.outline = parsed.outline
            project.parsed_content = {
                "parser": parser_name,
                "device": parsed.device,
                "model_path": parsed.model_path,
                "warning": parsed.warning,
                "pages": [
                    {"page_number": p.page_number, "text": p.text}
                    for p in parsed.pages
                ],
            }

            # Keep the extracted text next to the project.
            try:
                project_files.store_extracted_text(
                    project_id,
                    "\n\n".join(p.text for p in parsed.pages),
                )
            except Exception:
                logger.warning("Could not store the extracted text", exc_info=True)

            # And a copy of the images, so the project folder is complete.
            try:
                for image in parsed.images:
                    source = media_dir / image.path
                    if source.exists():
                        shutil.copy2(source, project_media / image.path)
            except Exception:
                logger.warning("Could not copy images into the project", exc_info=True)

            project.status = "ready"
            project.error = None
            db.add(project)
            db.commit()

            # Build the vector index so the dialogue can retrieve passages
            # instead of sending a truncated chapter.
            try:
                from app.services import vectorstore

                with Session(engine) as settings_db:
                    row = settings_service.get_settings_row(settings_db)
                    enabled = row.vector_search_enabled
                    embedding_model = row.embedding_model

                if enabled:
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
                            for chapter in stored_chapters
                        ],
                        embedding_model=embedding_model,
                    )
                    # The row in the session may be stale, so the count is
                    # written with a direct statement.
                    from sqlalchemy import text

                    db.execute(
                        text(
                            "UPDATE projects SET indexed_chunks = :chunks, "
                            "indexed_at = :at WHERE id = :pid"
                        ),
                        {
                            "chunks": chunk_total,
                            "at": datetime.now(UTC),
                            "pid": project_id,
                        },
                    )
                    db.commit()
                    logger.info(
                        "Project %s indexed: %s chunks", project_id, chunk_total
                    )
            except Exception:
                logger.warning(
                    "Vector indexing failed for project %s", project_id, exc_info=True
                )

            logger.info(
                "Project %s parsed with %s: %s pages, %s chapters, %s images",
                project_id,
                parser_name,
                parsed.page_count,
                len(stored_chapters),
                len(parsed.images),
            )
        except Exception as exc:
            logger.exception("Storing parsed content failed for project %s", project_id)
            db.rollback()
            project.status = "failed"
            project.error = f"Storing parsed content failed: {exc}"
            db.add(project)
            db.commit()
