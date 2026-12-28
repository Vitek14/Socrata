"""Unit tests for the Socratic marker protocol (no LLM needed)."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.socratic import (  # noqa: E402
    DialogueState,
    TurnResult,
    detect_language,
    _language_rule,
    _consume_marker,
    _finalize,
    _is_assessment,
    _is_duplicate,
    _strip_markers,
    detect_gaps_in_answer,
)

failures: list[str] = []


def check(label: str, condition: bool, detail: str = "") -> None:
    print(f"[{'PASS' if condition else 'FAIL'}] {label}{(' — ' + detail) if detail else ''}")
    if not condition:
        failures.append(label)


def test_marker_variants() -> None:
    result = TurnResult()
    check(
        "covered with list brackets",
        _consume_marker("[[COVERED:[0,2]]]", result) and result.covered == [0, 2],
        str(result.covered),
    )

    result = TurnResult()
    check(
        "covered empty list",
        _consume_marker("[[COVERED:[]]]", result) and result.covered == [],
        str(result.covered),
    )

    result = TurnResult()
    check(
        "covered with quoted indices",
        _consume_marker('[[COVERED:["0", "1"]]]', result) and result.covered == [0, 1],
        str(result.covered),
    )

    result = TurnResult()
    check(
        "covered plain",
        _consume_marker("[[COVERED:0,2]]", result) and result.covered == [0, 2],
        str(result.covered),
    )

    result = TurnResult()
    check(
        "status ask",
        _consume_marker("[[STATUS:ask]]", result) and result.status == "ask",
        result.status,
    )

    result = TurnResult()
    check(
        "status close",
        _consume_marker("[[STATUS:close]]", result) and result.status == "close",
        result.status,
    )

    result = TurnResult()
    ok = _consume_marker('[[GAPS:["how scaling works", "why it is divided"]]]', result)
    check(
        "gaps list",
        ok and result.gaps == ["how scaling works", "why it is divided"],
        str(result.gaps),
    )


def test_strip_markers() -> None:
    result = TurnResult()
    text = _strip_markers("[[COVERED:[0]]] What is attention?", result)
    check("marker stripped from text", "COVERED" not in text, text)
    check("marker recorded while stripping", result.covered == [0], str(result.covered))

    result = TurnResult()
    text = _strip_markers("How does [[STATUS:ask]] that work?", result)
    check("inline status stripped", "STATUS" not in text, text)
    check("inline status recorded", result.status == "ask", result.status)

    result = TurnResult()
    text = _strip_markers("No markers here.", result)
    check("plain text untouched", text == "No markers here.", text)


def test_assessment_filter() -> None:
    check(
        "assessment rejected",
        _is_assessment("student cannot explain the attention mechanism"),
    )
    check(
        "objective rejected",
        _is_assessment(
            "Explain the encoder stack structure",
            ["Explain the encoder stack structure"],
        ),
    )
    check(
        "objective with different case rejected",
        _is_assessment(
            "explain the encoder stack structure",
            ["Explain the encoder stack structure."],
        ),
    )
    check(
        "real gap kept",
        not _is_assessment("how the scaling factor is derived"),
    )


def test_answer_gap_detection() -> None:
    gaps = detect_gaps_in_answer(
        "I don't understand how the scaling factor is derived."
    )
    check("gap detected in answer", len(gaps) == 1, str(gaps))
    gaps = detect_gaps_in_answer("I think it works by scaling the dot product.")
    check("no false gap", gaps == [], str(gaps))


def test_duplicate_detection() -> None:
    existing = set()
    check("first gap is new", not _is_duplicate("how the multi-head splits", existing))
    check("a Cyrillic gap is kept", not _is_duplicate("как вычислить площадь", existing))
    check("a CJK gap is kept", not _is_duplicate("如何计算面积", existing))
    existing.add("how the multi-head splits")

    check(
        "model phrasing merges with answer phrasing",
        _is_duplicate(
            "I don't understand how the multi-head attention splits into multiple heads.",
            existing,
        ),
    )
    check(
        "identical text merges",
        _is_duplicate("how the multi-head splits", existing),
    )
    check(
        "different gap is kept",
        not _is_duplicate("why positional encoding is needed", existing),
    )


def test_closing_needs_every_objective() -> None:
    def state(covered: list[int], turn: int = 1, objectives: int = 3) -> DialogueState:
        return DialogueState(
            session_id=1,
            project_id=1,
            chapter_id=1,
            turn=turn,
            max_turns=10,
            objectives=[f"objective {i}" for i in range(objectives)],
            covered=list(covered),
            history=[],
        )

    # Two of six objectives is not a finished chapter.
    early = TurnResult(status="close", text="We are moving on to the next chapter.")
    _finalize(state([0, 1], objectives=6), early)
    check("closing early does not end the dialogue", not early.done, str(early.done))
    check("closing early keeps asking", early.status == "ask", early.status)

    # All of them: the close stands.
    done = TurnResult(status="close", text="That covers the chapter.")
    _finalize(state([0, 1, 2]), done)
    check("closing when every objective is covered ends it", done.done)

    # Out of turns: the dialogue ends whether the model asked to or not.
    spent = TurnResult(status="ask", text="One last question.")
    _finalize(state([0], turn=9), spent)
    check("the turn budget still ends it", spent.done)


def test_task_and_check() -> None:
    task_turn = TurnResult()
    ok = _consume_marker(
        '[[TASK:{"title":"Derive it","prompt":"Show the factor.",'
        '"kind":"derive","expects":"1/sqrt(d)"}]]',
        task_turn,
    )
    check("a task marker is read", ok and bool(task_turn.task), str(task_turn.task))
    check(
        "the task keeps its prompt",
        (task_turn.task or {}).get("prompt") == "Show the factor.",
        str(task_turn.task),
    )
    check("a task does not end the dialogue", not task_turn.done)

    verdict_turn = TurnResult()
    _consume_marker(
        '[[CHECK:{"verdict":"partial","feedback":"Missing the root."}]]',
        verdict_turn,
    )
    check(
        "a verdict is read",
        (verdict_turn.check or {}).get("verdict") == "partial",
        str(verdict_turn.check),
    )

    unknown = TurnResult()
    _consume_marker('[[CHECK:{"verdict":"excellent"}]]', unknown)
    check(
        "an unknown verdict becomes partial",
        (unknown.check or {}).get("verdict") == "partial",
        str(unknown.check),
    )

    broken = TurnResult()
    leaked = _strip_markers('[[TASK:{"title":"x"} Верно?', broken)
    check("a broken task marker is removed", "[[" not in leaked, leaked)


def test_broken_marker() -> None:
    # The model writes one closing bracket too few often enough to matter.
    result = TurnResult()
    text = _strip_markers("[[GAPS:[]] Верно, вопрос?", result)
    check("a marker one bracket short is removed", "[[" not in text, text)
    check("the question survives", "Верно" in text, text)
    check("no gaps are invented", result.gaps == [], str(result.gaps))

    truncated = TurnResult()
    cut = _strip_markers("[[COVERED:0,2 Вопрос без конца", truncated)
    check("a marker cut off mid-way is removed", "[[" not in cut, cut)


def test_language_detection() -> None:
    russian = (
        "Введение. Эта страница почти целиком посвящена титульному листу, "
        "на котором указаны авторы, название работы и аннотация."
    )
    english = (
        "This page is almost entirely devoted to the title page, which lists "
        "the authors, the title of the work and an abstract."
    )
    check("Russian text is recognised", detect_language(russian) == "Russian", detect_language(russian))
    check("English text is recognised", detect_language(english) == "English", detect_language(english))
    check("an empty sample says nothing", detect_language("") == "")

    rule, named = _language_rule("auto", russian)
    check("the prompt names the chapter's language", named == "Russian", rule)
    check("the rule is in the rule line", "Russian" in rule, rule)

    _, chosen = _language_rule("de", russian)
    check("a chosen language wins over the document", chosen == "German", chosen)

    _, unknown = _language_rule("auto", "x")
    check("a short sample names nothing", unknown == "")


if __name__ == "__main__":
    test_marker_variants()
    test_strip_markers()
    test_assessment_filter()
    test_answer_gap_detection()
    test_duplicate_detection()
    test_closing_needs_every_objective()
    test_task_and_check()
    test_broken_marker()
    test_language_detection()
    print()
    if failures:
        print(f"{len(failures)} FAILURES: {failures}")
        raise SystemExit(1)
    print("All marker tests passed.")
