"""Reading sessions and the Socratic dialogue (SSE)."""

from __future__ import annotations

import json
import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from sqlmodel import Session

from app.core.db import get_db
from app.crud import projects as crud
from app.models import Chapter, PlanSession, ReadingSession
from app.schemas import (
    ChapterOut,
    PlanSessionOut,
    ReadingSessionCreate,
    ReadingSessionOut,
    SocraticMessageOut,
    SocraticReplyRequest,
    SocraticStartRequest,
)
from app.services import socratic

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/sessions", tags=["sessions"])


def _session_or_404(db: Session, session_id: int) -> ReadingSession:
    session = db.get(ReadingSession, session_id)
    if session is None:
        raise HTTPException(status_code=404, detail=f"Session {session_id} not found")
    return session


def _chapter_out(chapter: Chapter) -> ChapterOut:
    return ChapterOut(
        id=chapter.id or 0,
        project_id=chapter.project_id,
        index=chapter.index,
        title=chapter.title,
        start_page=chapter.start_page,
        end_page=chapter.end_page,
        text=chapter.text,
        headings=chapter.headings,
        learning_objectives=chapter.learning_objectives,
    )


def _plan_session_out(plan_session: PlanSession) -> PlanSessionOut:
    return PlanSessionOut(
        id=plan_session.id or 0,
        order=plan_session.order,
        title=plan_session.title,
        chapter_indexes=plan_session.chapter_indexes,
        chapter_ids=plan_session.chapter_ids,
        page_start=plan_session.page_start,
        page_end=plan_session.page_end,
        estimated_minutes=plan_session.estimated_minutes,
        objectives=plan_session.objectives,
    )


@router.post(
    "/project/{project_id}",
    response_model=ReadingSessionOut,
    status_code=status.HTTP_201_CREATED,
)
def create_reading_session(
    project_id: int,
    payload: ReadingSessionCreate,
    db: Session = Depends(get_db),
) -> ReadingSessionOut:
    """Start a reading session for a plan item (or the next pending one)."""
    project = crud.get_project(db, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail=f"Project {project_id} not found")

    plan = crud.get_latest_plan(db, project_id)
    if plan is None:
        raise HTTPException(status_code=409, detail="Project has no learning plan yet")

    plan_sessions = crud.list_plan_sessions(db, plan.id or 0)
    if not plan_sessions:
        raise HTTPException(status_code=409, detail="Learning plan has no sessions")

    if payload.plan_session_id is not None:
        target = next(
            (ps for ps in plan_sessions if ps.id == payload.plan_session_id), None
        )
        if target is None:
            raise HTTPException(
                status_code=404,
                detail=f"Plan session {payload.plan_session_id} not found in this plan",
            )
    else:
        target = None
        for plan_session in plan_sessions:
            existing = db.exec(
                _sessions_for_plan_session(plan_session.id or 0)
            ).first()
            if existing is None:
                target = plan_session
                break
        if target is None:
            target = plan_sessions[0]

    existing = db.exec(_sessions_for_plan_session(target.id or 0)).first()
    if existing is not None:
        return _reading_session_out(db, existing)

    chapter = db.exec(
        _first_chapter(db, target.chapter_ids)
    ).first()
    if chapter is None:
        raise HTTPException(
            status_code=409,
            detail="The plan session does not map to any parsed chapter",
        )

    reading_session = ReadingSession(
        project_id=project_id,
        plan_session_id=target.id or 0,
        chapter_id=chapter.id or 0,
        status="in_progress",
        current_turn=0,
    )
    db.add(reading_session)
    db.commit()
    db.refresh(reading_session)
    return _reading_session_out(db, reading_session)


def _sessions_for_plan_session(plan_session_id: int):
    from sqlmodel import select

    return select(ReadingSession).where(ReadingSession.plan_session_id == plan_session_id)


def _first_chapter(db: Session, chapter_ids: list[int]):
    from sqlmodel import select

    if not chapter_ids:
        return select(Chapter).where(Chapter.id == -1)
    return select(Chapter).where(Chapter.id.in_(chapter_ids)).order_by(Chapter.index)


def _reading_session_out(db: Session, session: ReadingSession) -> ReadingSessionOut:
    chapter = db.get(Chapter, session.chapter_id)
    plan_session = db.get(PlanSession, session.plan_session_id)
    # ReadingSession.chapter_id anchors notes to the first chapter. The reading
    # and tutor both need the entire plan item, including all its figures.
    reading = _chapter_out(chapter) if chapter else None
    if reading and plan_session:
        reading.learning_objectives = plan_session.objectives or reading.learning_objectives
        if len(plan_session.chapter_ids) > 1:
            parts = db.exec(_first_chapter(db, plan_session.chapter_ids)).all()
            if parts:
                reading.title = plan_session.title
                reading.text = "\n\n".join(c.text for c in parts)
                reading.start_page, reading.end_page = parts[0].start_page, parts[-1].end_page
                reading.headings = [h for c in parts for h in c.headings]
    objectives = reading.learning_objectives if reading else []
    covered = [objectives[i] for i in socratic.covered_from_messages(db, session.id or 0, len(objectives))]
    return ReadingSessionOut(
        id=session.id or 0,
        project_id=session.project_id,
        plan_session_id=session.plan_session_id,
        chapter_id=session.chapter_id,
        status=session.status,
        current_turn=session.current_turn,
        summary=session.summary,
        created_at=session.created_at,
        chapter=reading,
        plan_session=_plan_session_out(plan_session) if plan_session else None,
        covered_objectives=covered,
    )


@router.get("/project/{project_id}", response_model=list[ReadingSessionOut])
def list_sessions(project_id: int, db: Session = Depends(get_db)) -> list[ReadingSessionOut]:
    return [_reading_session_out(db, s) for s in crud.list_reading_sessions(db, project_id)]


@router.get("/{session_id}", response_model=ReadingSessionOut)
def get_session(session_id: int, db: Session = Depends(get_db)) -> ReadingSessionOut:
    return _reading_session_out(db, _session_or_404(db, session_id))


@router.get("/{session_id}/messages", response_model=list[SocraticMessageOut])
def list_messages(session_id: int, db: Session = Depends(get_db)) -> list[SocraticMessageOut]:
    session = _session_or_404(db, session_id)
    return [
        SocraticMessageOut.model_validate(m)
        for m in crud.list_messages(db, session.id or 0)
        if m.kind in ("question", "answer", "closing", "task", "check") and m.content
    ]


@router.get("/{session_id}/context")
def retrieved_context(session_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    """The passages the tutor was given for the most recent turn."""
    session = _session_or_404(db, session_id)
    import json

    for message in reversed(crud.list_messages(db, session.id or 0)):
        if message.kind == "retrieved":
            try:
                return {"retrieved": json.loads(message.content)}
            except (json.JSONDecodeError, TypeError):
                return {"retrieved": []}
    return {"retrieved": []}


@router.post("/{session_id}/socratic/start")
def start_socratic(
    session_id: int,
    payload: SocraticStartRequest | None = None,
    db: Session = Depends(get_db),
):
    """Open the dialogue: stream the first probing question over SSE."""
    session = _session_or_404(db, session_id)
    if session.status == "completed" or session.current_turn > 0:
        raise HTTPException(status_code=409, detail="Dialogue already started. Reload to resume it.")

    chapter = db.get(Chapter, session.chapter_id)
    if chapter is None:
        raise HTTPException(status_code=404, detail="Chapter for this session is missing")

    plan_session = db.get(PlanSession, session.plan_session_id)
    objectives = plan_session.objectives if plan_session else []
    session_text = plan_session.text if plan_session else ""
    max_turns = payload.max_turns if payload else None

    state = socratic.build_state(
        db, session, chapter, objectives, max_turns, session_text=session_text,
        chapter_ids=plan_session.chapter_ids if plan_session else None,
    )
    return _stream_dialogue(db, session, chapter, state, user_message=None)


@router.post("/{session_id}/socratic/reply")
def reply_socratic(
    session_id: int,
    payload: SocraticReplyRequest,
    db: Session = Depends(get_db),
):
    """Send the student's answer and stream the next question (or the close)."""
    session = _session_or_404(db, session_id)
    if session.status == "completed":
        raise HTTPException(status_code=409, detail="Dialogue already completed")

    chapter = db.get(Chapter, session.chapter_id)
    if chapter is None:
        raise HTTPException(status_code=404, detail="Chapter for this session is missing")

    plan_session = db.get(PlanSession, session.plan_session_id)
    objectives = plan_session.objectives if plan_session else []
    session_text = plan_session.text if plan_session else ""
    state = socratic.build_state(
        db, session, chapter, objectives, None, session_text=session_text,
        chapter_ids=plan_session.chapter_ids if plan_session else None,
    )
    return _stream_dialogue(db, session, chapter, state, user_message=payload.content)


def _sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


def _stream_dialogue(
    db: Session,
    session: ReadingSession,
    chapter: Chapter,
    state: socratic.DialogueState,
    *,
    user_message: str | None,
) -> StreamingResponse:
    """Shared SSE generator for one dialogue turn."""
    from app.core.db import engine
    from sqlmodel import Session as SQLModelSession

    item = db.get(PlanSession, session.plan_session_id)
    if item and len(item.chapter_ids) > 1:
        state.reading_title = item.title
        state.reading_end_page = item.page_end

    def generator():
        try:
            yield _sse("meta", {"turn": state.turn, "max_turns": state.max_turns})

            stream, result = socratic.stream_turn(state, chapter, user_message)
            for delta in stream:
                yield _sse("delta", {"text": delta})

            with SQLModelSession(engine) as write_db:
                fresh = write_db.get(ReadingSession, session.id or 0)
                fresh_chapter = write_db.get(Chapter, chapter.id or 0)
                if fresh is None or fresh_chapter is None:
                    yield _sse("error", {"detail": "Session disappeared"})
                    return
                if fresh.current_turn != state.turn or fresh.status == "completed":
                    yield _sse("error", {"detail": "This session changed. Reload to continue."})
                    return
                gaps = socratic.persist_turn(
                    write_db,
                    fresh,
                    result,
                    user_content=user_message,
                    chapter=fresh_chapter,
                    objectives=state.objectives,
                )

            covered = result.covered_objectives
            yield _sse(
                "turn",
                {
                    "turn": state.turn + 1,
                    "status": result.status,
                    "done": result.done,
                    "text": result.text.strip(),
                    "covered": result.covered,
                    "covered_objectives": covered,
                    "gaps": [g.text for g in gaps],
                    "retrieved": result.retrieved,
                    "task": result.task,
                    "check": result.check,
                    "remaining_objectives": [
                        o for i, o in enumerate(state.objectives) if i not in state.covered
                    ],
                },
            )
            if result.done:
                yield _sse("done", {"summary": result.summary or result.text})
        except Exception as exc:  # pragma: no cover - defensive
            logger.exception("Dialogue streaming failed")
            yield _sse("error", {"detail": str(exc)})
        finally:
            # Release the GPU when the local model has been idle for a while.
            try:
                from app.services import model_manager
                from app.services import settings as settings_service

                with SQLModelSession(engine) as check_db:
                    row = settings_service.get_settings_row(check_db)
                    if row.auto_unload:
                        model_manager.maybe_unload(
                            row.base_url,
                            row.provider,
                            row.auto_unload,
                            row.unload_after_seconds,
                        )
            except Exception:
                logger.debug("Auto-unload check failed", exc_info=True)

    return StreamingResponse(
        generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/{session_id}/complete", response_model=ReadingSessionOut)
def complete_session(session_id: int, db: Session = Depends(get_db)) -> ReadingSessionOut:
    """Mark a session complete without a dialogue (user skipped)."""
    session = _session_or_404(db, session_id)
    from datetime import UTC, datetime

    session.status = "completed"
    session.completed_at = session.completed_at or datetime.now(UTC)
    db.add(session)
    db.commit()
    db.refresh(session)
    return _reading_session_out(db, session)
