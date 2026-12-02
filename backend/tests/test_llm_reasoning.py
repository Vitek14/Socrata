"""Test the separation of a reasoning model's answer from its chain of thought."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.llm_client import _answer_from_reasoning, _message_text  # noqa: E402

failures: list[str] = []


def check(label: str, condition: bool, detail: str = "") -> None:
    print(f"[{'PASS' if condition else 'FAIL'}] {label}{(' — ' + detail) if detail else ''}")
    if not condition:
        failures.append(label)


class _Message:
    def __init__(self, content: str | None, reasoning: str | None = None):
        self.content = content
        self.reasoning_content = reasoning


def test_content_wins() -> None:
    message = _Message("The answer is 42.", "lots of thinking")
    check("content is preferred", _message_text(message) == "The answer is 42.")


def test_reasoning_fallback() -> None:
    message = _Message(None, "Final Answer: OK")
    check("reasoning is the fallback", _message_text(message) == "OK")


def test_reasoning_cleanup() -> None:
    thinking = (
        "Here's a thinking process:\n\n"
        "1.  **Analyze User Input:**\n"
        "   - User asks: What is attention?\n\n"
        "2.  **Identify Constraints:**\n"
        "   - Reply with a question.\n\n"
        "Final Answer: What is the role of attention?\n"
    )
    result = _answer_from_reasoning(thinking)
    check("final answer is extracted", result == "What is the role of attention?", result)
    check("no thinking leaked", "Analyze" not in result, result)

    prose = (
        "Here is my reasoning:\n"
        "* Step one\n"
        "* Step two\n"
        "Attention lets the model weigh tokens against each other.\n"
    )
    result = _answer_from_reasoning(prose)
    check("preamble is dropped", not result.lower().startswith("here is"), result)
    check("the answer survives", "weigh tokens" in result, result)

    numbered = (
        "Let me think about this.\n"
        "1. First consider the definition.\n"
        "2. Then the mechanism.\n"
        "Attention lets the model weigh tokens.\n"
    )
    result = _answer_from_reasoning(numbered)
    check("numbered steps are dropped", "First consider" not in result, result)
    check("the answer survives", "weigh tokens" in result, result)


def test_empty() -> None:
    check("no content at all", _message_text(_Message(None, None)) == "")
    check("empty content", _message_text(_Message("", None)) == "")


if __name__ == "__main__":
    test_content_wins()
    test_reasoning_fallback()
    test_reasoning_cleanup()
    test_empty()
    print()
    if failures:
        print(f"{len(failures)} FAILURES: {failures}")
        raise SystemExit(1)
    print("All reasoning tests passed.")
