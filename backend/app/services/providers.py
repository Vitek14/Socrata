"""Talking to the model providers: listing their models and testing the link.

Providers are reached over their OpenAI-compatible API:

* **llama.cpp** — a router started with ``--models-preset`` lists its
  presets at ``/models`` (and ``/v1/models``).
* **Ollama** — the local daemon answers on ``/api/tags``; the cloud service
  answers on ``https://ollama.com/api/tags`` with a bearer token.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

import httpx

logger = logging.getLogger(__name__)

# Where each provider lives.  The chat endpoints are OpenAI-compatible, so the
# base URL stops at /v1 and the client appends /chat/completions.
PROVIDER_BASE_URLS = {
    "llamacpp": "http://127.0.0.1:9931/v1",
    "ollama": "http://127.0.0.1:11434/v1",
    "ollama_cloud": "https://ollama.com/v1",
    "openrouter": "https://openrouter.ai/api/v1",
}

# Where the model list lives.  This is not the OpenAI-compatible base.
PROVIDER_MODEL_LIST_URLS = {
    "ollama": "{root}/api/tags",
    "ollama_cloud": "https://ollama.com/api/tags",
    "llamacpp": "{root}/models",
}


def provider_base_url(provider: str, configured: str = "") -> str:
    """The chat base URL for a provider.

    A configured URL always wins; the built-in value is only the default.
    """
    if configured:
        return configured
    return PROVIDER_BASE_URLS.get(provider, PROVIDER_BASE_URLS["llamacpp"])


@dataclass
class DiscoveredModel:
    id: str
    source: str = ""
    loaded: bool = False
    size: int | None = None
    details: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "source": self.source,
            "loaded": self.loaded,
            "size": self.size,
            "details": self.details,
        }


@dataclass
class DiscoveryResult:
    ok: bool
    models: list[DiscoveredModel] = field(default_factory=list)
    detail: str = ""
    endpoint: str = ""


def _base(base_url: str) -> str:
    return base_url.rstrip("/").removesuffix("/v1")


def discover_models(
    provider: str,
    base_url: str = "",
    api_key: str = "",
    timeout: float = 30.0,
) -> DiscoveryResult:
    """List the models a provider exposes."""
    if provider == "ollama_cloud":
        return _discover_ollama_cloud(api_key, timeout)
    if provider == "ollama":
        return _discover_ollama(
            provider_base_url(provider, base_url), timeout
        )
    return _discover_llamacpp(
        provider_base_url(provider, base_url), timeout
    )


def _discover_llamacpp(base_url: str, timeout: float) -> DiscoveryResult:
    if not base_url:
        return DiscoveryResult(ok=False, detail="No base URL is configured.")

    root = _base(base_url)
    endpoint = f"{root}/models"
    try:
        with httpx.Client(timeout=timeout) as client:
            response = client.get(endpoint)
    except Exception as exc:
        return DiscoveryResult(
            ok=False,
            detail=f"Could not reach {endpoint}: {exc}",
            endpoint=endpoint,
        )

    if response.status_code >= 400:
        return DiscoveryResult(
            ok=False,
            detail=f"{endpoint} answered {response.status_code}.",
            endpoint=endpoint,
        )

    try:
        payload = response.json()
    except Exception:
        return DiscoveryResult(
            ok=False,
            detail=f"{endpoint} did not return JSON.",
            endpoint=endpoint,
        )

    models: list[DiscoveredModel] = []
    for entry in payload.get("data", []) or []:
        identifier = entry.get("id") or entry.get("name") or ""
        if not identifier:
            continue
        status = entry.get("status") or {}
        preset = status.get("preset") or entry.get("preset") or ""
        models.append(
            DiscoveredModel(
                id=identifier,
                source="llama.cpp",
                loaded=str(status.get("value", "")).lower() == "loaded",
                details={
                    "context": entry.get("context_length")
                    or _context_from_preset(preset),
                    "architecture": entry.get("architecture", ""),
                },
            )
        )

    if not models:
        return DiscoveryResult(
            ok=False,
            detail=f"{endpoint} returned no models.",
            endpoint=endpoint,
        )

    return DiscoveryResult(ok=True, models=models, endpoint=endpoint)


def _context_from_preset(preset: str) -> int | None:
    for line in preset.splitlines():
        if line.strip().startswith("ctx-size"):
            digits = "".join(ch for ch in line if ch.isdigit())
            return int(digits) if digits else None
    return None


def _discover_ollama(base_url: str, timeout: float) -> DiscoveryResult:
    if not base_url:
        return DiscoveryResult(ok=False, detail="No base URL is configured.")

    root = _base(base_url)
    endpoint = f"{root}/api/tags"
    try:
        with httpx.Client(timeout=timeout) as client:
            response = client.get(endpoint)
    except Exception as exc:
        return DiscoveryResult(
            ok=False,
            detail=f"Could not reach {endpoint}: {exc}",
            endpoint=endpoint,
        )

    if response.status_code >= 400:
        return DiscoveryResult(
            ok=False,
            detail=f"{endpoint} answered {response.status_code}.",
            endpoint=endpoint,
        )

    try:
        payload = response.json()
    except Exception:
        return DiscoveryResult(
            ok=False, detail=f"{endpoint} did not return JSON.", endpoint=endpoint
        )

    models = [
        DiscoveredModel(
            id=entry.get("name", ""),
            source="ollama",
            size=entry.get("size"),
            details={
                "family": (entry.get("details") or {}).get("family", ""),
                "parameters": (entry.get("details") or {}).get("parameter_size", ""),
                "modified_at": entry.get("modified_at", ""),
            },
        )
        for entry in payload.get("models", []) or []
        if entry.get("name")
    ]

    if not models:
        return DiscoveryResult(
            ok=False, detail=f"{endpoint} returned no models.", endpoint=endpoint
        )

    return DiscoveryResult(ok=True, models=models, endpoint=endpoint)


def _discover_ollama_cloud(api_key: str, timeout: float) -> DiscoveryResult:
    endpoint = "https://ollama.com/api/tags"
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    try:
        with httpx.Client(timeout=timeout) as client:
            response = client.get(endpoint, headers=headers)
    except Exception as exc:
        return DiscoveryResult(
            ok=False, detail=f"Could not reach {endpoint}: {exc}", endpoint=endpoint
        )

    if response.status_code >= 400:
        return DiscoveryResult(
            ok=False,
            detail=f"{endpoint} answered {response.status_code}.",
            endpoint=endpoint,
        )

    try:
        payload = response.json()
    except Exception:
        return DiscoveryResult(
            ok=False, detail=f"{endpoint} did not return JSON.", endpoint=endpoint
        )

    models = [
        DiscoveredModel(
            id=entry.get("name", "") or entry.get("model", ""),
            source="ollama-cloud",
            size=entry.get("size"),
            details={
                "family": (entry.get("details") or {}).get("family", ""),
                "parameters": (entry.get("details") or {}).get("parameter_size", ""),
                "capabilities": entry.get("capabilities", []),
            },
        )
        for entry in payload.get("models", []) or []
        if entry.get("name") or entry.get("model")
    ]

    if not models:
        return DiscoveryResult(
            ok=False, detail=f"{endpoint} returned no models.", endpoint=endpoint
        )

    return DiscoveryResult(ok=True, models=models, endpoint=endpoint)


# --------------------------------------------------------------------------
# Connection test
# --------------------------------------------------------------------------
def test_connection(
    provider: str,
    base_url: str,
    model: str,
    api_key: str = "",
    timeout: float = 60.0,
) -> dict[str, Any]:
    """Send a tiny completion to check the provider really answers."""
    from app.services import llm_client

    from app.services.settings import LlmConfig

    # Testing unsaved settings must not redirect concurrent tutor requests.
    client = llm_client._build_client(LlmConfig(provider, base_url, api_key, model))
    started = __import__("time").perf_counter()
    try:
        response = client.chat.completions.create(
            model=model or llm_client.model_name(),
            messages=[{"role": "user", "content": "ping"}],
            max_tokens=16,
            temperature=0,
        )
    except Exception as exc:
        return {
            "ok": False,
            "detail": str(exc),
            "elapsed_ms": 0,
            "provider": provider,
            "base_url": base_url,
        }

    finally:
        client.close()

    elapsed = int((__import__("time").perf_counter() - started) * 1000)
    message = response.choices[0].message
    text = (getattr(message, "content", None) or "").strip()
    if not text:
        text = (getattr(message, "reasoning_content", None) or "").strip()

    return {
        "ok": True,
        "detail": text[:200] or "(the provider answered with no text)",
        "elapsed_ms": elapsed,
        "provider": provider,
        "base_url": base_url,
        "model": model or llm_client.model_name(),
    }
