"""Thin wrapper around the OpenAI-compatible chat completions API.

Works with llama.cpp's server, OpenRouter, Ollama's compat endpoint, or any
other OpenAI-compatible provider.  No provider-specific behaviour is baked in
beyond the base URL and optional attribution headers.

The provider configuration comes from the runtime settings (which the settings
screen writes), falling back to the environment variables.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterator
from typing import Any

from openai import OpenAI

from app.core.config import settings

logger = logging.getLogger(__name__)

_client: OpenAI | None = None


def current_config() -> Any:
    """The active LLM configuration (settings row, else environment)."""
    from app.core.db import Session as SQLModelSession
    from app.core.db import engine
    from app.services.settings import effective_config

    try:
        with SQLModelSession(engine) as db:
            return effective_config(db)
    except Exception:
        logger.debug("Could not read runtime settings", exc_info=True)
        from app.services.settings import LlmConfig

        return LlmConfig(
            provider="local",
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key,
            model=settings.llm_model,
            openrouter_site_url=settings.openrouter_site_url,
            openrouter_site_name=settings.openrouter_site_name,
        )


def _build_client(config: Any = None) -> OpenAI:
    config = config or current_config()

    headers: dict[str, str] = {}
    if config.openrouter_site_url:
        headers["HTTP-Referer"] = config.openrouter_site_url
    if config.openrouter_site_name:
        headers["X-Title"] = config.openrouter_site_name

    kwargs: dict[str, Any] = {
        "base_url": config.base_url,
        "timeout": settings.llm_timeout,
        # Never silently repeat a potentially billable course or tutor request.
        "max_retries": 0,
    }
    # System proxies can intercept localhost, including private study material.
    from urllib.parse import urlsplit

    if urlsplit(config.base_url).hostname in ("localhost", "127.0.0.1", "::1"):
        import httpx
        kwargs["http_client"] = httpx.Client(trust_env=False, timeout=settings.llm_timeout)
    # Local servers usually need no key; OpenAI-compatible SDKs reject "".
    if config.api_key:
        kwargs["api_key"] = config.api_key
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


def _mark_used() -> None:
    """Record that the provider was just used, for the auto-unload timer."""
    try:
        from app.services import model_manager

        config = current_config()
        model_manager.mark_used(config.base_url)
    except Exception:
        logger.debug("Could not mark provider usage", exc_info=True)


def reset_client() -> None:
    """Drop the cached client (used after settings change / in tests)."""
    global _client
    _client = None


#: Providers that answer without an API key.  Everything else needs one.
KEYLESS_PROVIDERS = ("llamacpp", "local", "ollama", "vllm", "lmstudio", "")


def readiness() -> tuple[bool, str]:
    """Whether the model is set up and reachable enough to ask questions.

    A missing key, a missing address or a local server that is not running
    all look the same from the app: questions never come back.  Saying so
    before the first dialogue is better than a timeout afterwards.
    """
    try:
        config = current_config()
    except Exception as error:
        return False, f"The model settings could not be read: {error}"

    if not (config.base_url or "").strip():
        return False, (
            "No model address is set. Choose a provider in the settings, or "
            "point it at a local llama.cpp or Ollama server."
        )

    provider = (config.provider or "").strip().lower()
    if provider not in KEYLESS_PROVIDERS and not (config.api_key or "").strip():
        return False, (
            f"{provider} needs an API key, and none is saved. Add one in the "
            "settings."
        )

    if not (config.model or "").strip():
        return False, (
            'No model is chosen. Press "Retrieve models" in the settings, '
            "or type the id your server serves."
        )

    return True, ""


def model_name() -> str:
    """The model id sent to the provider.

    The model is never hardcoded.  When it is unset we fall back to a generic
    id: local servers such as llama.cpp serve a single model and generally
    ignore the field, while cloud providers require a real id.
    """
    return (current_config().model or "").strip() or "local-model"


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

    _mark_used()
    return get_client().chat.completions.create(**kwargs)


def _message_text(message: Any) -> str:
    """Extract the assistant text from a completion message.

    Reasoning models (Nemotron, Qwen3, DeepSeek-R1, ...) put their chain of
    thought in ``reasoning_content`` and the answer in ``content``.  When the
    answer is missing the reasoning is the best we have, but it is trimmed to
    the part after the last "final answer" marker, so the thinking does not
    leak into the app.
    """
    content = getattr(message, "content", None)
    if content and content.strip():
        return content.strip()

    reasoning = getattr(message, "reasoning_content", None)
    if reasoning and reasoning.strip():
        return _answer_from_reasoning(reasoning)
    return ""


def _answer_from_reasoning(reasoning: str) -> str:
    """Pull the answer out of a chain of thought."""
    text = reasoning.strip()

    # The model often restates the answer after one of these markers.
    for marker in ("final answer:", "final answer", "answer:", "\nAnswer:"):
        index = text.lower().rfind(marker.lower())
        if index != -1:
            candidate = text[index + len(marker) :].strip()
            if candidate:
                return candidate

    # Otherwise drop the numbered reasoning steps and the preamble, and keep
    # the prose that answers the question.
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    kept: list[str] = []
    for line in lines:
        stripped = line.lstrip("#*-> ").strip()
        if not stripped:
            continue
        if stripped[0:1].isdigit():
            continue
        if stripped.lower().startswith(
            ("here is", "here's", "thinking", "let me", "okay,", "first,", "next,")
        ):
            continue
        kept.append(stripped)
    if kept:
        return "\n".join(kept).strip()

    return text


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
    _mark_used()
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
