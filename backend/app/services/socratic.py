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
from app.core.db import engine
from app.models import Chapter, KnowledgeGap, ReadingSession, SocraticMessage
from app.services import llm_client

logger = logging.getLogger(__name__)

STATUS_RE = re.compile(r"^\[\[STATUS:(ask|close)\]\]\s*$")
COVERED_RE = re.compile(r"^\[\[COVERED:(\[?[\d,\s]*\]?)\]\]\s*$")
GAPS_RE = re.compile(r"^\[\[GAPS:(\[.*\])\]\]\s*$")

# Matches a marker anywhere in the text.  Indices may be written as bare
# numbers or as JSON strings, and the list brackets are optional:
# [[COVERED:0,2]], [[COVERED:[0,2]]] and [[COVERED:["0", "2"]]] are all valid.
_INDEX = r"(?:[0-9]+|[\"'][0-9]+[\"'])"
MARKER_RE = re.compile(
    r"\[\[(?:STATUS:(?P<status>ask|close)"
    rf"|COVERED:(?P<covered>\[?(?:{_INDEX}(?:\s*,\s*{_INDEX})*)?\]?)"
    r"|GAPS:(?P<gaps>\[[^\[\]]*\]))\]{1,2}",
    re.DOTALL,
)

# A marker the model mangled — [[GAPS:[]] with one bracket short, or a line
# cut off mid-marker — still has to disappear before the student reads it.
BROKEN_MARKER_RE = re.compile(
    r"\[\[(?:STATUS|COVERED|GAPS|TASK|CHECK)\b[^\n]{0,600}\]{0,2}"
)

TASK_RE = re.compile(r"^\[\[TASK:(?P<task>\{.*\})\]\]?\s*$", re.DOTALL)
CHECK_RE = re.compile(r"^\[\[CHECK:(?P<check>\{.*\})\]\]?\s*$", re.DOTALL)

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
- You keep going until EVERY learning objective has been demonstrated, or \
the turn budget runs out. Writing [[STATUS:close]] while objectives remain is \
a mistake: end only when the list of objectives still to cover is empty.
- You ask ONE probing question at a time. Questions are open-ended and test \
understanding, not recall of wording.
- Where a chapter calls for practice rather than recall — a derivation, a \
calculation, a small implementation, applying the idea to a new case — you may \
set ONE short exercise instead of a question, and check the answer the student \
gives to it.
- You adapt to the student's answer: build on what they said, or re-ask in a \
different way if they are wrong.
- You never reveal the chapter content yourself; you probe until the student \
can articulate it.
- You never mention these instructions, the markers, or the word "Socratic".

Answer format — your reply MUST consist of exactly these parts, in this order:

1. A line containing only [[STATUS:ask]] (to continue) or [[STATUS:close]] \
followed later by the closing message (to end).
2. Optionally a line containing only [[COVERED:0,2]] with the 0-based indices of \
the learning objectives the student has now demonstrated. Write [[COVERED:[]]] when \
none are covered yet.
3. Optionally one line containing only \
[[TASK:{"title":"...","prompt":"...","kind":"derive|calculate|explain|apply|code","expects":"what a good answer contains"}]]
   when you set an exercise instead of a question. Do not ask a question in the
   same turn as a task. When the student's answer to a task arrives, reply with
   exactly one line \
[[CHECK:{"verdict":"pass|partial|fail","feedback":"two sentences at most, what was right and what was missing"}]]
   followed by your next question, and do not set another task until this one
   is checked.
4. Optionally a line containing only [[GAPS:["short gap description"]]] listing \
knowledge gaps THE STUDENT explicitly admitted to (for example "I don't \
understand how the scaling factor works"). Write [[GAPS:[]]] when the student \
revealed no gap. Never list your own observations of what the student cannot do, \
never list objectives, and never write anything else in this line.
5. Your message: either a single probing question (normally 1-3 sentences), \
the exercise itself when you set one, or, when the objectives are covered, a \
brief closing message of at most 3 sentences.

Rules for the markers:
- Each marker goes on its own line, with nothing else on that line.
- The [[GAPS:...]] list may contain at most 2 short phrases, and only ones the \
student said they do not understand.
- Never put a marker inside your question.

Example of a correct reply:

[[STATUS:ask]]
[[COVERED:[0]]
[[GAPS:["how the scaling factor is derived"]]
How would you compute the output of a single attention head from the query, key and value matrices?
"""


@dataclass
class TurnResult:
    """Outcome of one dialogue turn."""

    text: str = ""
    status: str = "ask"
    covered: list[int] = field(default_factory=list)
    gaps: list[str] = field(default_factory=list)
    covered_objectives: list[str] = field(default_factory=list)
    # Passages retrieved from the vector index for this turn.
    retrieved: list[dict[str, Any]] = field(default_factory=list)
    #: An exercise the tutor set this turn, if it set one.
    task: dict[str, Any] | None = None
    #: The verdict on the student's answer to the previous exercise.
    check: dict[str, Any] | None = None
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
    #: The language the questions are asked in: "auto" follows the chapter,
    #: anything else is an ISO code or an English language name.
    language: str = "auto"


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

    # One question per objective is not enough to demonstrate six of them:
    # the model needs room to come back to one it did not get an answer for.
    wanted = max_turns or settings.socratic_max_turns
    limit = max(wanted, len(objectives) * 2)
    limit = max(1, min(limit, 30))

    from app.services import settings as settings_service

    row = settings_service.get_settings_row(db)
    language = (row.socratic_language or settings.socratic_language or "auto").strip()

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
        language=language,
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


def retrieved_context(
    project_id: int,
    query: str,
    chapter_ids: list[int] | None = None,
    top_k: int | None = None,
) -> list[Any]:
    """Passages from the vector index most relevant to the student's answer.

    Returns an empty list when the index is unavailable, in which case the
    caller falls back to the truncated chapter text.
    """
    from app.services import settings as settings_service
    from app.services import vectorstore

    try:
        with Session(engine) as db:
            row = settings_service.get_settings_row(db)
            if not row.vector_search_enabled:
                return []
            limit = top_k or row.retrieval_top_k
    except Exception:
        logger.warning("Could not read retrieval settings", exc_info=True)
        return []

    if not query.strip():
        return []

    try:
        return vectorstore.query(
            settings.storage_dir,
            project_id,
            query,
            top_k=limit,
            chapter_ids=chapter_ids,
        )
    except Exception:
        logger.warning("Vector retrieval failed", exc_info=True)
        return []


def build_context(
    state: DialogueState,
    chapter: Chapter,
    session_text: str = "",
    student_message: str | None = None,
) -> tuple[str, list[dict[str, Any]]]:
    """Build the material the tutor may draw on.

    When the vector index is available the passages relevant to what the
    student just said are retrieved, so long chapters are no longer cut off.
    Otherwise the chapter text is truncated as before.

    Returns (context_text, retrieved_passages).
    """
    chapter_ids = [state.chapter_id] if state.chapter_id else None
    passages: list[Any] = []

    if student_message:
        passages = retrieved_context(
            state.project_id,
            student_message,
            chapter_ids=chapter_ids,
        )

    if passages:
        blocks: list[str] = []
        for passage in passages:
            heading = passage.chapter_title or "Chapter"
            location = (
                f" (pages {passage.page_start}-{passage.page_end})"
                if passage.page_start
                else ""
            )
            blocks.append(f"### {heading}{location}\n{passage.text}")
        context = "\n\n".join(blocks)
        return context, [p.as_dict() for p in passages]

    return context_text(chapter, session_text), []


def system_message(
    state: DialogueState,
    chapter: Chapter,
    student_message: str | None = None,
) -> tuple[str, list[dict[str, Any]]]:
    """Build the system prompt and the passages retrieved for this turn."""
    objectives_block = "\n".join(
        f"{index}. {objective}" for index, objective in enumerate(state.objectives)
    )
    covered_block = ", ".join(str(i) for i in state.covered) or "none"
    remaining = [i for i in range(len(state.objectives)) if i not in state.covered]
    remaining_block = (
        ", ".join(str(i) for i in remaining) if remaining else "none — every one is done"
    )

    context, passages = build_context(
        state, chapter, state.session_text, student_message
    )
    if passages:
        source_note = (
            "Relevant passages retrieved from the document (reference for you "
            "only — never quote them verbatim):"
        )
    else:
        source_note = (
            "Chapter content (reference for you only — never quote it verbatim):"
        )

    language_line, language_name = _language_rule(state.language, context)

    prompt = (
        f"{SYSTEM_PROMPT}\n\n"
        f"{language_line}\n"
        f"Learning objectives for this chapter:\n{objectives_block}\n\n"
        f"Objectives already demonstrated by the student: {covered_block}\n"
        f"Objectives still to cover: {remaining_block} — you may only write "
        "[[STATUS:close]] when this line says every one is done.\n"
        f"Chapter title: {chapter.title}\n"
        f"Chapter pages: {chapter.start_page}-{chapter.end_page}\n\n"
        f"{source_note}\n"
        f"---\n{context}\n---\n"
        f"Maximum remaining questions before you must close: "
        f"{max(0, state.max_turns - state.turn)}.\n"
    )

    if state.turn == 0:
        prompt += "Start with the first probing question now."
    elif remaining:
        prompt += (
            "Continue with a question about objective "
            f"{remaining[0]}, or about what the student just said."
        )

    # Said last on purpose: an instruction at the end of a long prompt is
    # the one that is followed.
    if language_name:
        prompt += (
            f"\nWrite your question in {language_name} — every word of it, "
            "not in English unless the chapter is English."
        )

    return prompt, passages


#: ISO codes the settings screen offers, so the prompt can name the
#: language instead of passing a two-letter code to the model.
LANGUAGE_NAMES = {
    "en": "English",
    "ru": "Russian",
    "uk": "Ukrainian",
    "de": "German",
    "fr": "French",
    "es": "Spanish",
    "pt": "Portuguese",
    "it": "Italian",
    "pl": "Polish",
    "tr": "Turkish",
    "zh": "Chinese",
    "ja": "Japanese",
    "ko": "Korean",
    "ar": "Arabic",
    "hi": "Hindi",
}


#: Stems that identify a Latin-script language, by how often they appear.
#: Enough to tell German from French in a paragraph of prose; a short or
#: mixed sample is simply left undecided.
_LATIN_HINTS: dict[str, tuple[str, ...]] = {
    "English": (" the ", " and ", " of the ", " is ", " that ", " with "),
    "German": (" der ", " die ", " und ", " ist ", " nicht ", " ein "),
    "French": (" les ", " des ", " est ", " une ", " que ", " pour "),
    "Spanish": (" los ", " las ", " una ", " que ", " para ", " del "),
    "Portuguese": (" dos ", " uma ", " que ", " para ", " não ", " com "),
    "Italian": (" gli ", " una ", " che ", " per ", " non ", " sono "),
    "Polish": (" nie ", " jest ", " się ", " oraz ", " który ", " dla "),
    "Turkish": (" bir ", " ve ", " bu ", " için ", " ile ", " olarak "),
}


def detect_language(text: str) -> str:
    """The language a piece of text is written in, when it is obvious.

    Only the script is looked at for the non-Latin languages, plus a count
    of common words for Latin ones.  This is not a language detector; it is
    enough to stop a Russian chapter being questioned in English, and it
    says nothing when the sample is too short or too mixed to tell.
    """
    sample = (text or "")[:20000]
    if not sample.strip():
        return ""

    counts = {
        "cyrillic": 0,
        "han": 0,
        "kana": 0,
        "hangul": 0,
        "arabic": 0,
        "devanagari": 0,
        "greek": 0,
        "latin": 0,
    }

    for character in sample:
        code = ord(character)
        if 0x0400 <= code <= 0x04FF:
            counts["cyrillic"] += 1
        elif 0x4E00 <= code <= 0x9FFF:
            counts["han"] += 1
        elif 0x3040 <= code <= 0x30FF:
            counts["kana"] += 1
        elif 0xAC00 <= code <= 0xD7AF:
            counts["hangul"] += 1
        elif 0x0600 <= code <= 0x06FF:
            counts["arabic"] += 1
        elif 0x0900 <= code <= 0x097F:
            counts["devanagari"] += 1
        elif 0x0370 <= code <= 0x03FF:
            counts["greek"] += 1
        elif ("a" <= character.lower() <= "z"):
            counts["latin"] += 1

    letters = sum(counts.values())
    if letters < 20:
        return ""

    for script, language in (
        ("hangul", "Korean"),
        ("kana", "Japanese"),
        ("han", "Chinese"),
        ("arabic", "Arabic"),
        ("devanagari", "Hindi"),
        ("greek", "Greek"),
    ):
        if counts[script] >= letters * 0.2:
            return language

    if counts["cyrillic"] >= letters * 0.4:
        # Ukrainian has letters Russian does not use.
        lowered = sample.lower()
        if any(letter in lowered for letter in ("і", "ї", "є", "ґ")):
            return "Ukrainian"
        return "Russian"

    if counts["latin"] >= letters * 0.6:
        lowered = f" {' '.join(sample.lower().split())} "
        scored = {
            language: sum(lowered.count(stem) for stem in stems)
            for language, stems in _LATIN_HINTS.items()
        }
        best = max(scored, key=lambda language: scored[language])
        runner_up = sorted(scored.values())[-2] if len(scored) > 1 else 0
        if scored[best] >= 3 and scored[best] > runner_up:
            return best

    return ""


def _language_rule(language: str, sample: str = "") -> tuple[str, str]:
    """The instruction, and the language it names (or "" if unknown)."""
    language = (language or "auto").strip()
    if language.lower() in ("", "auto", "document", "same"):
        # Ask the model to work it out and it answers in English anyway, so
        # the language is worked out here and named.
        guessed = detect_language(sample)
        if guessed:
            return (
                f"Language: the chapter is written in {guessed}. Ask your "
                f"questions in {guessed}.",
                guessed,
            )
        return (
            "Language: ask your questions in the language of the chapter "
            "content above, whatever it is. If that language is not English, "
            "your question must not be in English.",
            "",
        )

    named = LANGUAGE_NAMES.get(language.lower(), language)
    return (
        f"Language: ask your questions and write your closing remarks in "
        f"{named}, even though this instruction and the chapter may be in "
        "another language.",
        named,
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
    prompt, passages = system_message(state, chapter, user_message)
    messages: list[dict[str, Any]] = [{"role": "system", "content": prompt}]
    messages.extend(state.history[-12:])
    if user_message:
        messages.append({"role": "user", "content": user_message})

    result = TurnResult(
        covered=[], gaps=[], covered_objectives=[], retrieved=passages
    )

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
                cleaned = _strip_markers(line, result).strip()
                if not cleaned:
                    continue
                body.append(cleaned)
                yield cleaned + "\n"
        if pending.strip():
            line = pending.strip()
            if not _consume_marker(line, result):
                cleaned = _strip_markers(line, result).strip()
                if cleaned:
                    body.append(cleaned)
                    yield cleaned + "\n"

        result.text = "\n".join(body).strip()
        _finalize(state, result)

    return generator(), result


def _consume_marker(line: str, result: TurnResult) -> bool:
    """Interpret a reserved marker line.  Returns True if the line was a marker."""
    stripped = line.strip()

    task = TASK_RE.match(stripped)
    if task is not None:
        payload = _json_object(task.group("task"))
        if payload:
            result.task = payload
        return True

    check = CHECK_RE.match(stripped)
    if check is not None:
        payload = _json_object(check.group("check"))
        if payload:
            verdict = str(payload.get("verdict", "")).strip().lower()
            if verdict not in ("pass", "partial", "fail"):
                verdict = "partial"
            result.check = {
                "verdict": verdict,
                "feedback": str(payload.get("feedback", "")).strip(),
            }
        return True

    match = MARKER_RE.fullmatch(stripped)
    if match is None:
        return False

    if match.group("status"):
        result.status = match.group("status")
        return True

    if match.group("covered") is not None:
        raw = match.group("covered").strip().strip("[]")
        result.covered = []
        for part in raw.split(","):
            cleaned = part.strip().strip("\"'")
            if cleaned.isdigit():
                result.covered.append(int(cleaned))
        return True

    if match.group("gaps") is not None:
        try:
            payload = json.loads(match.group("gaps").strip())
        except json.JSONDecodeError:
            payload = []
        if isinstance(payload, list):
            result.gaps = [str(item).strip() for item in payload if str(item).strip()]
        return True

    return False


def _json_object(raw: str) -> dict[str, Any]:
    """Parse a marker's JSON object, tolerating a trailing comma."""
    raw = raw.strip()
    for candidate in (raw, re.sub(r",\s*}", "}", raw)):
        try:
            loaded = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        return loaded if isinstance(loaded, dict) else {}

    logger.debug("Could not read a task marker: %s", raw[:200])
    return {}


def _strip_markers(text: str, result: TurnResult) -> str:
    """Remove every marker from ``text``, recording what they said.

    The model sometimes emits a marker glued to the message instead of on its
    own line, so markers are extracted from anywhere in the text.
    """
    if "[[" not in text:
        return text

    def replace(match: re.Match[str]) -> str:
        _consume_marker(match.group(0), result)
        return ""

    cleaned = MARKER_RE.sub(replace, text)

    # What is left can be a marker the model broke — [[GAPS:[]] one bracket
    # short — and that must not reach the student either.
    return BROKEN_MARKER_RE.sub("", cleaned).strip()


def _finalize(state: DialogueState, result: TurnResult) -> None:
    result.covered_objectives = [
        state.objectives[i] for i in result.covered if 0 <= i < len(state.objectives)
    ]
    for index in result.covered:
        if index not in state.covered:
            state.covered.append(index)

    remaining = [i for i in range(len(state.objectives)) if i not in state.covered]

    if result.status == "close" and remaining and state.turn + 1 < state.max_turns:
        # The model wanted to finish with objectives still open.  Saying
        # "moving on to the next chapter" there is how a dialogue ends after
        # two of six objectives; the turn continues instead.
        logger.warning(
            "session %s tried to close with objectives %s still open",
            state.session_id,
            remaining,
        )
        result.status = "ask"
        result.done = False
        result.summary = ""
    elif result.status == "close" or state.turn + 1 >= state.max_turns:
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


# The model sometimes reports its own assessment of the student ("student
# cannot explain X") as a gap.  Those are objective assessments, not gaps the
# student admitted to, so they are dropped.
ASSESSMENT_PREFIXES = (
    "student ",
    "the student ",
    "objective",
    "objectives",
    "remaining objective",
    "unmet objective",
    "not yet covered",
)


def _is_assessment(text: str, objectives: list[str] | None = None) -> bool:
    """True if the text is the tutor's assessment rather than a student gap."""
    lowered = text.strip().lower()
    if any(lowered.startswith(prefix) for prefix in ASSESSMENT_PREFIXES):
        return True

    # A gap that restates a learning objective is an assessment, not a gap.
    if objectives:
        for objective in objectives:
            normalized = objective.strip().lower().rstrip(".")
            if not normalized:
                continue
            if lowered == normalized or lowered in normalized:
                return True
    return False


def _normalize(text: str) -> str:
    """Lowercase and strip filler words so two phrasings can be compared."""
    lowered = text.strip().lower()
    lowered = re.sub(r"^(i (do not|don't) understand|i am not sure about|)\s*", "", lowered)
    lowered = re.sub(r"[^a-z0-9 ]+", " ", lowered)
    return re.sub(r"\s+", " ", lowered).strip()


def _is_duplicate(text: str, existing: set[str]) -> bool:
    """True if ``text`` says the same thing as something already recorded."""
    normalized = _normalize(text)
    if not normalized:
        return True
    words = set(normalized.split())
    for other in existing:
        other_normalized = _normalize(other)
        if not other_normalized:
            continue
        if normalized == other_normalized:
            return True
        # One is a prefix of the other ("how scaling works" / "how scaling
        # works in detail").
        if normalized.startswith(other_normalized) or other_normalized.startswith(normalized):
            return True
        other_words = set(other_normalized.split())
        if words and other_words:
            overlap = len(words & other_words) / min(len(words), len(other_words))
            if overlap >= 0.8:
                return True
    return False


def persist_turn(
    db: Session,
    reading_session: ReadingSession,
    result: TurnResult,
    *,
    user_content: str | None,
    chapter: Chapter,
    objectives: list[str] | None = None,
) -> list[KnowledgeGap]:
    """Store the assistant message, coverage markers and any new gaps."""
    created: list[KnowledgeGap] = []
    state_objectives = objectives or chapter.learning_objectives or []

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

    if result.retrieved:
        db.add(
            SocraticMessage(
                session_id=reading_session.id or 0,
                role="assistant",
                content=json.dumps(result.retrieved),
                turn=reading_session.current_turn,
                kind="retrieved",
            )
        )

    if result.task:
        db.add(
            SocraticMessage(
                session_id=reading_session.id or 0,
                role="assistant",
                content=json.dumps(result.task),
                turn=reading_session.current_turn,
                kind="task",
            )
        )

    if result.check:
        db.add(
            SocraticMessage(
                session_id=reading_session.id or 0,
                role="assistant",
                content=json.dumps(result.check),
                turn=reading_session.current_turn,
                kind="check",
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

    # The model's own gap list and the heuristic scan of the student's answer
    # often describe the same thing, so near-duplicates are merged.
    gap_texts = list(result.gaps)
    if user_content:
        gap_texts.extend(detect_gaps_in_answer(user_content))

    for text in gap_texts:
        cleaned = text.strip()
        if not cleaned or cleaned.lower() in existing:
            continue
        if _is_assessment(cleaned, state_objectives):
            continue
        if _is_duplicate(cleaned, existing):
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
