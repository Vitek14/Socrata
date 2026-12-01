"""Learning-plan generation via the LLM.

The LLM only sees the table of contents / headings / page ranges — never the
chapter bodies — so it organises the material instead of summarizing it.
"""

from __future__ import annotations

import logging
from typing import Any

from sqlmodel import Session

from app.models import Chapter, LearningPlan, PlanSession, Project
from app.services import llm_client

logger = logging.getLogger(__name__)

CHUNK_GUIDANCE = {
    "small": "Many short sessions (aim for 1 small chapter per session).",
    "medium": "A balanced number of sessions (roughly 2-3 chapters per session).",
    "large": "Few, longer sessions (group several chapters together).",
}

SYSTEM_PROMPT = """You are the learning planner for Socrata, a study companion.
You will be given a document's table of contents (headings with page numbers) and \
chapter/page ranges.

Your job is ONLY to organise this material into an ordered learning plan. \
You must NOT summarize, paraphrase, explain, or quote the content of the chapters, \
and you must NOT invent content — you only know the headings and page ranges.

Respond with a single JSON object and nothing else, in this exact shape:

{
  "sessions": [
    {
      "title": "short session title",
      "chapters": [<chapter index numbers covered, in order>],
      "page_start": <int>,
      "page_end": <int>,
      "estimated_minutes": <int>,
      "objectives": ["learning objective 1", "learning objective 2"]
    }
  ]
}

Rules:
- Use every chapter index exactly once, in ascending order across sessions.
- "chapters" must contain real chapter indices from the list you were given.
- "page_start"/"page_end" must be real page numbers from the list you were given.
- "estimated_minutes" should be realistic for reading (roughly 2 minutes per page).
- "objectives" are short, concrete learning goals for that session, derived from \
the headings only. They are used later as the stopping criterion of a Socratic \
dialogue, so they must be checkable by questioning.
"""


def _outline_payload(project: Project, chapters: list[Chapter]) -> str:
    lines = [f"Document: {project.title}", f"Total pages: {project.page_count}", ""]
    lines.append("Headings (with page numbers):")
    for heading in project.outline[:200]:
        page = int(heading.get("page", 0) or 0)
        level = int(heading.get("level", 1) or 1)
        lines.append(f"  p.{page} (h{level}) {heading.get('title', '')}")
    if not project.outline:
        lines.append("  (none detected)")

    lines.append("")
    lines.append("Chapters (index, page range, title):")
    for chapter in chapters:
        lines.append(
            f"  [{chapter.index}] pages {chapter.start_page}-{chapter.end_page}: {chapter.title}"
        )
    return "\n".join(lines)


def generate_plan(
    session: Session,
    project: Project,
    chapters: list[Chapter],
    *,
    chunk_size: str = "medium",
    pace: str | None = None,
) -> tuple[LearningPlan, list[PlanSession]]:
    """Ask the LLM for a plan and persist it.  Returns (plan, plan_sessions)."""
    guidance = CHUNK_GUIDANCE.get(chunk_size, CHUNK_GUIDANCE["medium"])
    user_prompt = (
        f"Chunk size preference: {chunk_size}.\n{guidance}\n"
        + (f"Pace preference: {pace}\n" if pace else "")
        + f"\n{_outline_payload(project, chapters)}\n\n"
        "Produce the learning plan as JSON."
    )

    raw = llm_client.chat_completion_text(
        [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0.2,
        max_tokens=2000,
    )

    try:
        payload = llm_client.extract_json_object(raw)
    except ValueError:
        logger.warning("Plan LLM response was not valid JSON; using heuristic fallback")
        payload = _heuristic_plan(chapters, chunk_size)

    sessions_payload = payload.get("sessions") if isinstance(payload, dict) else None
    if not isinstance(sessions_payload, list) or not sessions_payload:
        logger.warning("Plan LLM response had no sessions; using heuristic fallback")
        sessions_payload = _heuristic_plan(chapters, chunk_size)

    plan = LearningPlan(
        project_id=project.id or 0,
        chunk_size=chunk_size,
        raw_response=raw,
        model=llm_client.model_name(),
    )
    session.add(plan)
    session.commit()
    session.refresh(plan)

    chapter_by_index = {c.index: c for c in chapters}
    plan_sessions: list[PlanSession] = []

    for order, item in enumerate(sessions_payload):
        if not isinstance(item, dict):
            continue
        raw_indexes = item.get("chapters") or []
        indexes: list[int] = []
        for value in raw_indexes:
            try:
                index = int(value)
            except (TypeError, ValueError):
                continue
            if index in chapter_by_index and index not in indexes:
                indexes.append(index)
        if not indexes:
            continue

        chapter_ids = [chapter_by_index[i].id for i in indexes if chapter_by_index[i].id]
        page_start = int(item.get("page_start") or chapter_by_index[indexes[0]].start_page)
        page_end = int(item.get("page_end") or chapter_by_index[indexes[-1]].end_page)
        try:
            minutes = int(item.get("estimated_minutes") or 0)
        except (TypeError, ValueError):
            minutes = 0
        if minutes <= 0:
            minutes = max(15, (page_end - page_start + 1) * 2)

        objectives = [str(o).strip() for o in (item.get("objectives") or []) if str(o).strip()]

        session_text = "\n\n".join(
            chapter_by_index[i].text for i in indexes if chapter_by_index[i].text
        )

        plan_session = PlanSession(
            plan_id=plan.id or 0,
            project_id=project.id or 0,
            order=order,
            title=str(item.get("title") or f"Session {order + 1}").strip(),
            chapter_indexes=indexes,
            chapter_ids=chapter_ids,
            page_start=page_start,
            page_end=page_end,
            estimated_minutes=minutes,
            objectives=objectives,
            text=session_text,
        )
        session.add(plan_session)
        plan_sessions.append(plan_session)

    session.commit()
    for plan_session in plan_sessions:
        session.refresh(plan_session)

    return plan, plan_sessions


def _heuristic_plan(chapters: list[Chapter], chunk_size: str) -> list[dict[str, Any]]:
    """Fallback plan used when the LLM output cannot be used."""
    group_size = {"small": 1, "medium": 2, "large": 3}.get(chunk_size, 2)
    payload: list[dict[str, Any]] = []
    for start in range(0, len(chapters), group_size):
        group = chapters[start : start + group_size]
        if not group:
            continue
        payload.append(
            {
                "title": group[0].title,
                "chapters": [c.index for c in group],
                "page_start": group[0].start_page,
                "page_end": group[-1].end_page,
                "estimated_minutes": max(15, (group[-1].end_page - group[0].start_page + 1) * 2),
                "objectives": [],
            }
        )
    return payload
