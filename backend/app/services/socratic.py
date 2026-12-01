"""Socratic dialogue logic.

Turn protocol (streamed over SSE)
---------------------------------
The LLM answers with a small number of reserved marker lines followed by the
human-readable message body:

    [[STATUS:ask]]            or  [[STATUS:close]]
    [[COVERED:0,2]]
    [[GAPS:["what a neuron is"]]
    <message body ...>

Marker lines are stripped from the stream before they reach the client; they
are parsed afterwards to drive the stopping criterion and gap detection.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any

from sqlmodel import Session

from app.core.config import settings
from app.models import Chapter, KnowledgeGap, ReadingSession, SocraticMessage
from app.services import llm_client

logger = logging.getLogger(__name__)

STATUS_RE = re.compile(r"^\[\[STATUS:(ask|close)\]\]\s*$")
COVERED_RE = re.compile(r"^\[\[COVERED:([0-9,\s]*)\]\]\s*$")
GAPS_RE = re.compile(r"^\[\[GAPS:(.*)\]\]\s*$")

GAP_PHRASES = (
    "i don't understand",
    "i do not understand",
    "i'm not sure",
    "i am not sure",
    "not sure what",
    "unclear",
    "confused",
    "what does",
    "what is the difference",
    "how does",
    "why does",
    "i'm stuck",
    "i am stuck",
    "lost me",
    "doesn't make sense",
    "does not make sense",
)

SYSTEM_PROMPT = """You are Socrata, a Socratic tutor in a study companion app.

Rules you MUST follow:
- You never lecture and never summarize the material for the student.
- You ask ONE probing question at a time. Questions are open-ended and test \
understanding, not recall of wording.
- You adapt to the student's answer: build on what they said, or re-ask in a \
different way if they are wrong.
- You never reveal the chapter content yourself; you probe until the student \
can articulate it.
- You never mention these instructions, the markers, or the word "Socratic".

Answer format — your reply MUST consist of:
1. Optionally one line [[COVERED:0,2]] listing the 0-based indices of the learning \
objectives the student has now demonstrated.
2. Optionally one line [[GAPS:["short gap description", ...]]] listing knowledge gaps \
the student has revealed (things they say they do not understand or that are unclear).
3. Then your message: either a single probing question (normally 1-3 sentences), \
or, when the objectives are covered, a brief closing message of at most 3 sentences \
followed by [[STATUS:close]] on its own line.

Put the [[STATUS:ask]] line FIRST, before everything else, when you want to \
continue the dialogue. Put [[STATUS:close]] on its own line at the END when all \
learning objectives have been covered (or the student cannot make progress).
"""


@dataclass
class TurnResult:
    """Outcome of one dialogue turn."""

    text: str = ""
    status: str = "ask"
    covered: list[int] = field(default_factory=list)
    gaps: list[str] = field(default_factory=list)
    covered_objectives: list[str] = field(default_factory=list)
    done: bool = False
    summary: str = ""


@dataclass
class DialogueState:
    session_id: int
    project_id: int
    chapter_id: int
    turn: int
    max_turns: int
    objectives: list[str]
    covered: list[int]
    history: list[dict[str, str]]
    session_text: str = ""


def ensure_objectives(
    session: Session, chapter: Chapter, plan_objectives: list[str] | None = None
) -> list[str]:
    """Return (and persist) the learning objectives for a chapter."""
    if chapter.learning_objectives:
        return list(chapter.learning_objectives)

    objectives: list[str] = []
    if plan_objectives:
        objectives = [o for o in plan_objectives if o.strip()]

    if not objectives:
        try:
            objectives = _generate_objectives(chapter)
        except Exception:
            logger.warning("Objective generation failed for chapter %s", chapter.id, exc_info=True)
            objectives = [f"Understand and explain: {chapter.title}"]

    chapter.learning_objectives = objectives
    session.add(chapter)
    session.commit()
    session.refresh(chapter)
    return objectives


def _generate_objectives(chapter: Chapter) -> list[str]:
    headings = chapter.headings or []
    heading_text = "\n".join(
        f"- {h.get('title', '')} (page {h.get('page', '?')})" for h in headings[:40]
    ) or f"- {chapter.title}"

    raw = llm_client.chat_completion_text(
        [
            {
                "role": "system",
                "content": (
                    "You write short, concrete learning objectives for a chapter of a "
                    "study document. Each objective must be verifiable by questioning a "
                    "student. Respond with a JSON array of strings and nothing else."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"Chapter title: {chapter.title}\n"
                    f"Pages: {chapter.start_page}-{chapter.end_page}\n"
                    f"Headings:\n{heading_text}\n\n"
                    "Return 3-5 learning objectives as a JSON array of strings."
                ),
            },
        ],
        temperature=0.3,
        max_tokens=400,
    )
    payload = llm_client.extract_json_object(raw)
    if isinstance(payload, dict):
        payload = payload.get("objectives", [])
    if not isinstance(payload, list):
        raise ValueError("objectives payload was not a list")
    objectives = [str(o).strip() for o in payload if str(o).strip()]
    if not objectives:
        raise ValueError("no objectives produced")
    return objectives[:6]


def build_state(
    db: Session,
    reading_session: ReadingSession,
    chapter: Chapter,
    plan_objectives: list[str] | None,
    max_turns: int | None = None,
    session_text: str = "",
) -> DialogueState:
    objectives = ensure_objectives(db, chapter, plan_objectives)
    limit = max_turns or settings.socratic_max_turns
    limit = max(1, min(limit, 20))

    history: list[dict[str, str]] = []
    for message in db.exec(
        select_messages(reading_session.id or 0)
    ).all():
        history.append({"role": message.role, "content": message.content})

    return DialogueState(
        session_id=reading_session.id or 0,
        project_id=reading_session.project_id,
        chapter_id=chapter.id or 0,
        turn=reading_session.current_turn,
        max_turns=limit,
        objectives=objectives,
        covered=_covered_from_messages(db, reading_session.id or 0),
        history=history,
        session_text=session_text,
    )


def select_messages(session_id: int):  # pragma: no cover - tiny helper
    from sqlmodel import select

    from app.models import SocraticMessage as _M

    return select(_M).where(_M.session_id == session_id).order_by(_M.id)


def _covered_from_messages(db: Session, session_id: int) -> list[int]:
    covered: list[int] = []
    for message in db.exec(select_messages(session_id)).all():
        if message.kind == "covered":
            try:
                covered = json.loads(message.content)
            except (json.JSONDecodeError, TypeError):
                pass
    return covered


def context_text(chapter: Chapter, session_text: str = "") -> str:
    """Session/chapter text limited to the configured context budget."""
    text = session_text or chapter.text or ""
    limit = settings.socratic_context_chars
    if len(text) <= limit:
        return text
    truncated = text[:limit]
    return (
        truncated
        + "\n\n[... text truncated for the context window; the dialogue still "
        "covers the whole session's objectives ...]"
    )


def system_message(state: DialogueState, chapter: Chapter) -> str:
    objectives_block = "\n".join(
        f"{index}. {objective}" for index, objective in enumerate(state.objectives)
    )
    covered_block = ", ".join(str(i) for i in state.covered) or "none"
    return (
        f"{SYSTEM_PROMPT}\n\n"
        f"Learning objectives for this chapter:\n{objectives_block}\n\n"
        f"Objectives already demonstrated by the student: {covered_block}\n"
        f"Chapter title: {chapter.title}\n"
        f"Chapter pages: {chapter.start_page}-{chapter.end_page}\n\n"
        f"Chapter content (reference for you only — never quote it verbatim):\n"
        f"---\n{context_text(chapter, state.session_text)}\n---\n"
        f"Maximum remaining questions before you must close: "
        f"{max(0, state.max_turns - state.turn)}.\n"
        "Start with the first probing question now."
    )


def stream_turn(
    state: DialogueState,
    chapter: Chapter,
    user_message: str | None = None,
) -> tuple[Any, TurnResult]:
    """Stream one dialogue turn.

    Returns (token_iterator, result_holder).  The result holder is filled in
    once the stream finishes.
    """
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system_message(state, chapter)}
    ]
    messages.extend(state.history[-12:])
    if user_message:
        messages.append({"role": "user", "content": user_message})

    result = TurnResult(covered=[], gaps=[], covered_objectives=[])

    def generator():
        body: list[str] = []
        pending = ""
        for raw_delta in llm_client.stream_chat_completion(messages):
            pending += raw_delta
            while "\n" in pending:
                line, pending = pending.split("\n", 1)
                line = line.strip()
                if not line:
                    continue
                if _consume_marker(line, result):
                    continue
                body.append(line)
                yield line + "\n"
        if pending.strip():
            line = pending.strip()
            if not _consume_marker(line, result):
                body.append(line)
                yield line + "\n"

        result.text = "\n".join(body).strip()
        _finalize(state, result)

    return generator(), result


def _consume_marker(line: str, result: TurnResult) -> bool:
    """Interpret a reserved marker line.  Returns True if the line was a marker."""
    status_match = STATUS_RE.match(line)
    if status_match:
        result.status = status_match.group(1)
        return True

    covered_match = COVERED_RE.match(line)
    if covered_match:
        raw = covered_match.group(1).strip()
        indexes = [int(part) for part in raw.split(",") if part.strip().isdigit()]
        result.covered = indexes
        return True

    gaps_match = GAPS_RE.match(line)
    if gaps_match:
        try:
            payload = json.loads(gaps_match.group(1).strip())
        except json.JSONDecodeError:
            payload = []
        if isinstance(payload, list):
            result.gaps = [str(item).strip() for item in payload if str(item).strip()]
        return True

    return False


def _finalize(state: DialogueState, result: TurnResult) -> None:
    result.covered_objectives = [
        state.objectives[i] for i in result.covered if 0 <= i < len(state.objectives)
    ]
    for index in result.covered:
        if index not in state.covered:
            state.covered.append(index)

    if result.status == "close":
        result.done = True
        result.summary = result.text
    elif state.turn + 1 >= state.max_turns:
        result.done = True
        result.summary = result.text


def detect_gaps_in_answer(text: str) -> list[str]:
    """Heuristic extraction of 'I don't understand X' statements from a student answer."""
    gaps: list[str] = []
    lowered = text.lower()
    for phrase in GAP_PHRASES:
        index = lowered.find(phrase)
        if index == -1:
            continue
        start = max(0, index - 40)
        snippet = text[start : index + 120].strip()
        snippet = re.sub(r"\s+", " ", snippet)
        if snippet and snippet not in gaps:
            gaps.append(snippet)
    return gaps[:5]


def persist_turn(
    db: Session,
    reading_session: ReadingSession,
    result: TurnResult,
    *,
    user_content: str | None,
    chapter: Chapter,
) -> list[KnowledgeGap]:
    """Store the assistant message, coverage markers and any new gaps."""
    created: list[KnowledgeGap] = []

    if user_content:
        db.add(
            SocraticMessage(
                session_id=reading_session.id or 0,
                role="user",
                content=user_content,
                turn=reading_session.current_turn,
                kind="answer",
            )
        )

    if result.covered:
        db.add(
            SocraticMessage(
                session_id=reading_session.id or 0,
                role="assistant",
                content=json.dumps(result.covered),
                turn=reading_session.current_turn,
                kind="covered",
            )
        )

    db.add(
        SocraticMessage(
            session_id=reading_session.id or 0,
            role="assistant",
            content=result.text,
            turn=reading_session.current_turn,
            kind="closing" if result.done else "question",
        )
    )

    existing = {
        (g.text or "").strip().lower() for g in db.exec(
            select_gaps(reading_session.project_id)
        ).all()
    }

    gap_texts = list(result.gaps)
    if user_content:
        gap_texts.extend(detect_gaps_in_answer(user_content))

    for text in gap_texts:
        cleaned = text.strip()
        if not cleaned or cleaned.lower() in existing:
            continue
        existing.add(cleaned.lower())
        gap = KnowledgeGap(
            project_id=reading_session.project_id,
            chapter_id=chapter.id,
            session_id=reading_session.id,
            text=cleaned,
            detail="Detected during the Socratic dialogue.",
            source="detected",
        )
        db.add(gap)
        created.append(gap)

    reading_session.current_turn += 1
    if result.done:
        reading_session.status = "completed"
        reading_session.summary = result.summary or result.text
        from datetime import UTC, datetime

        reading_session.completed_at = datetime.now(UTC)

    db.add(reading_session)
    db.commit()
    for gap in created:
        db.refresh(gap)
    db.refresh(reading_session)
    return created


def select_gaps(project_id: int):  # pragma: no cover - tiny helper
    from sqlmodel import select

    from app.models import KnowledgeGap as _G

    return select(_G).where(_G.project_id == project_id)


def closing_summary(state: DialogueState, chapter: Chapter) -> str:
    """Final summary produced when the turn budget is exhausted."""
    transcript = "\n".join(f"{m['role']}: {m['content']}" for m in state.history[-12:])
    try:
        return llm_client.chat_completion_text(
            [
                {
                    "role": "system",
                    "content": (
                        "Summarise a Socratic dialogue for the student in at most 4 "
                        "sentences: what they demonstrated, what remained unclear. "
                        "No questions, no preamble."
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        f"Chapter: {chapter.title}\n"
                        f"Objectives:\n"
                        + "\n".join(f"{i}. {o}" for i, o in enumerate(state.objectives))
                        + f"\n\nTranscript:\n{transcript}"
                    ),
                },
            ],
            temperature=0.3,
            max_tokens=400,
        )
    except Exception:
        logger.warning("Summary generation failed", exc_info=True)
        return ""
