"""Plan from compact chapter metadata, never document bodies. Local mode uses no tokens."""

from __future__ import annotations

import logging
from typing import Any

from sqlmodel import Session

from app.models import Chapter, LearningPlan, PlanSession, Project
from app.services import llm_client

logger = logging.getLogger(__name__)

GROUP_SIZE = {"small": 1, "medium": 2, "large": 3}
SYSTEM_PROMPT = """You are the learning planner for Socrata. Group the supplied chapter indices
into reading sessions, using each exactly once in ascending order. Use the document language.
Do not summarize or invent content. Give 1-3 short, testable objectives based only on the headings.
Return JSON only: {"sessions":[{"title":"...","chapters":[0,1],"estimated_minutes":30,"objectives":["..."]}]}"""


def _outline_payload(project: Project, chapters: list[Chapter]) -> str:
    # Include every chapter once, then spend the remaining budget on subheadings.
    lines = [project.title[:140]]
    seen = set()
    for c in chapters:
        lines.append(f"[{c.index}] p.{c.start_page}-{c.end_page} {c.title[:100]}")
        seen.add(c.title.casefold())
    remaining = 3600 - sum(len(s) + 1 for s in lines)
    for h in project.outline or []:
        if not chapters[0].start_page <= (h.get("page") or 0) <= chapters[-1].end_page:
            continue
        title = str(h.get("title", "")).strip()[:90]
        if not title or title.casefold() in seen:
            continue
        line = f"p.{h.get('page')} {title}"
        remaining -= len(line) + 1
        if remaining < 0:
            break
        lines.append(line)
        seen.add(title.casefold())
    return "\n".join(lines)


def _heuristic_plan(chapters: list[Chapter], chunk_size: str) -> list[dict[str, Any]]:
    size = GROUP_SIZE.get(chunk_size, 2)
    return [{"title": " · ".join(c.title for c in group), "chapters": [c.index for c in group],
             "objectives": [f"Explain: {c.title}" for c in group]}
            for i in range(0, len(chapters), size) if (group := chapters[i:i + size])]


def _validated(raw: str, chapters: list[Chapter]) -> list[dict[str, Any]]:
    value = llm_client.extract_json_object(raw)
    items = value.get("sessions") if isinstance(value, dict) else None
    if not isinstance(items, list) or not items:
        raise ValueError("Missing sessions")
    order = []
    for item in items:
        indexes = item.get("chapters") if isinstance(item, dict) else None
        if not isinstance(indexes, list) or not indexes:
            raise ValueError("Empty session")
        if any(isinstance(i, bool) or not str(i).isdigit() for i in indexes):
            raise ValueError("Invalid chapter index")
        item["chapters"] = [int(i) for i in indexes]
        order.extend(item["chapters"])
    if order != [c.index for c in chapters]:
        raise ValueError("Missing, duplicate, or out-of-order chapters")
    return items


def generate_plan(session: Session, project: Project, chapters: list[Chapter], *,
                  chunk_size: str = "medium", pace: str | None = None,
                  local: bool = True) -> tuple[LearningPlan, list[PlanSession]]:
    raw, model = "", "Local"
    items = _heuristic_plan(chapters, chunk_size)
    if not local:
        # A long book cannot fit in one completion. Bound input and output per
        # batch and repair only the affected batch, never omit the last chapters.
        model = llm_client.model_name()
        items = []
        for start in range(0, len(chapters), 16):
            batch = chapters[start:start + 16]
            response = llm_client.chat_completion_text([
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": (
                    f"About {GROUP_SIZE[chunk_size]} chapters per session. Pace: {pace or 'normal'}.\n"
                    + _outline_payload(project, batch))},
            ], temperature=0.2, max_tokens=2000)
            raw += response + "\n"
            try:
                items.extend(_validated(response, batch))
            except ValueError:
                logger.warning("Invalid plan batch at %d; grouping locally", start)
                items.extend(_heuristic_plan(batch, chunk_size))
                model = "Local fallback"

    plan = LearningPlan(project_id=project.id, chunk_size=chunk_size, raw_response=raw, model=model)
    session.add(plan)
    session.flush()
    by_index = {c.index: c for c in chapters}
    sessions = []
    for order, item in enumerate(items):
        group = [by_index[i] for i in item["chapters"]]
        first, last = group[0], group[-1]
        minutes = item.get("estimated_minutes")
        if type(minutes) is not int or not 1 <= minutes <= 1440:
            minutes = max(10, (last.end_page - first.start_page + 1) * 2)
        goals = item.get("objectives")
        objectives = [o.strip()[:220] for o in goals if isinstance(o, str) and o.strip()] if isinstance(goals, list) else []
        # The PDF is authoritative for ranges; never trust generated page numbers.
        reading = PlanSession(
            plan_id=plan.id, project_id=project.id, order=order,
            title=str(item.get("title") or first.title)[:180], chapter_indexes=item["chapters"],
            chapter_ids=[c.id for c in group], page_start=first.start_page, page_end=last.end_page,
            estimated_minutes=minutes, objectives=objectives[:6] or [f"Explain: {c.title}" for c in group],
            text="\n\n".join(c.text for c in group),
        )
        session.add(reading)
        sessions.append(reading)
    session.commit()
    return plan, sessions
