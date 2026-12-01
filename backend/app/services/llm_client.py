"""Thin wrapper around the OpenAI-compatible chat completions API.

Works with llama.cpp's server, OpenRouter, Ollama's compat endpoint, or any
other OpenAI-compatible provider.  No provider-specific behaviour is baked in
beyond the base URL and optional attribution headers.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

from openai import OpenAI

from app.core.config import settings

_client: OpenAI | None = None


def _build_client() -> OpenAI:
    headers: dict[str, str] = {}
    if settings.openrouter_site_url:
        headers["HTTP-Referer"] = settings.openrouter_site_url
    if settings.openrouter_site_name:
        headers["X-Title"] = settings.openrouter_site_name

    kwargs: dict[str, Any] = {
        "base_url": settings.llm_base_url,
        "timeout": settings.llm_timeout,
    }
    # Local servers usually need no key; OpenAI-compatible SDKs reject "".
    if settings.llm_api_key:
        kwargs["api_key"] = settings.llm_api_key
    else:
        kwargs["api_key"] = "not-needed"
    if headers:
        kwargs["default_headers"] = headers
    return OpenAI(**kwargs)


def get_client() -> OpenAI:
    global _client
    if _client is None:
        _client = _build_client()
    return _client


def reset_client() -> None:
    """Drop the cached client (used after settings change / in tests)."""
    global _client
    _client = None


def model_name() -> str:
    """The model id sent to the provider.

    ``LLM_MODEL`` is never hardcoded.  When it is unset we fall back to a
    generic id: local servers such as llama.cpp serve a single model and
    generally ignore the field, while cloud providers require a real id.
    """
    return settings.llm_model.strip() or "local-model"


def chat_completion(
    messages: list[dict[str, Any]],
    stream: bool = False,
    *,
    temperature: float | None = None,
    max_tokens: int | None = None,
    response_format: dict[str, Any] | None = None,
) -> Any:
    """Single chat completion call.  Returns the response object (or a stream)."""
    kwargs: dict[str, Any] = {
        "model": model_name(),
        "messages": messages,
        "stream": stream,
        "temperature": settings.llm_temperature if temperature is None else temperature,
        "max_tokens": settings.llm_max_tokens if max_tokens is None else max_tokens,
    }
    if response_format is not None:
        kwargs["response_format"] = response_format

    return get_client().chat.completions.create(**kwargs)


def _message_text(message: Any) -> str:
    """Extract the assistant text from a completion message.

    Reasoning models (Nemotron, DeepSeek-R1, ...) may return their answer in a
    separate ``reasoning_content`` field and leave ``content`` empty, so the
    reasoning is used as a fallback.
    """
    content = getattr(message, "content", None)
    if content:
        return content.strip()
    reasoning = getattr(message, "reasoning_content", None)
    if reasoning:
        return reasoning.strip()
    return ""


def chat_completion_text(
    messages: list[dict[str, Any]],
    *,
    temperature: float | None = None,
    max_tokens: int | None = None,
) -> str:
    """Non-streaming call returning the assistant message text."""
    response = chat_completion(
        messages, stream=False, temperature=temperature, max_tokens=max_tokens
    )
    return _message_text(response.choices[0].message)


def stream_chat_completion(messages: list[dict[str, Any]]) -> Iterator[str]:
    """Yield text deltas from a streaming chat completion.

    Reasoning models stream their chain of thought in ``reasoning_content``
    and the actual answer in ``content``.  Only the answer is yielded; if the
    model produced nothing but reasoning, the reasoning is yielded at the end
    so the caller still gets something.
    """
    stream = get_client().chat.completions.create(
        model=model_name(),
        messages=messages,
        stream=True,
        temperature=settings.llm_temperature,
        max_tokens=settings.llm_max_tokens,
    )

    reasoning: list[str] = []
    produced_answer = False
    for chunk in stream:
        if not chunk.choices:
            continue
        delta = chunk.choices[0].delta
        if delta is None:
            continue
        content = getattr(delta, "content", None)
        if content:
            produced_answer = True
            yield content
            continue
        thought = getattr(delta, "reasoning_content", None)
        if thought:
            reasoning.append(thought)

    if not produced_answer and reasoning:
        yield "".join(reasoning)


def extract_json_object(text: str) -> Any:
    """Best-effort extraction of a JSON value from an LLM response.

    Handles fenced code blocks and leading/trailing prose around the payload.
    """
    candidate = text.strip()
    if candidate.startswith("```"):
        candidate = candidate.strip("`")
        if candidate.lower().startswith("json"):
            candidate = candidate[4:]
        candidate = candidate.strip()

    try:
        return json.loads(candidate)
    except json.JSONDecodeError:
        pass

    # Fall back to the outermost {...} or [...] block.
    for opening, closing in (("{", "}"), ("[", "]")):
        start = candidate.find(opening)
        end = candidate.rfind(closing)
        if start != -1 and end > start:
            try:
                return json.loads(candidate[start : end + 1])
            except json.JSONDecodeError:
                continue
    raise ValueError(f"Could not parse JSON from LLM response: {text[:400]!r}")
