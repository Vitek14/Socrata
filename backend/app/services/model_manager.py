"""Managing the local model server: listing what is loaded and unloading it.

Different local servers expose this differently, so each is probed:

* **llama.cpp** — the router exposes ``/slots`` and an ``/unload`` endpoint
  when ``--models-dir`` is used; a single-model server can only be stopped.
* **Ollama** — ``POST /api/generate`` with ``keep_alive: 0`` unloads a model.

The manager never stops a process it did not start: it only asks the server to
release the weights.
"""

from __future__ import annotations

import logging
import time
from typing import Any

import httpx

logger = logging.getLogger(__name__)

# Remember when the local provider was last used, so the auto-unload timer
# can be evaluated without polling the server.
_last_used: dict[str, float] = {}


def mark_used(base_url: str) -> None:
    """Record that the given provider was just used."""
    _last_used[base_url] = time.time()


def idle_seconds(base_url: str) -> float:
    used = _last_used.get(base_url)
    if used is None:
        return float("inf")
    return time.time() - used


def _base(base_url: str) -> str:
    return base_url.rstrip("/").removesuffix("/v1")


def list_local_models(base_url: str = "") -> list[dict[str, Any]]:
    """List the models the local server has loaded."""
    if not base_url:
        return []
    base = _base(base_url)

    try:
        with httpx.Client(timeout=10) as client:
            response = client.get(f"{base}/slots")
            if response.status_code == 200:
                payload = response.json()
                slots = payload if isinstance(payload, list) else payload.get("slots", [])
                models: list[dict[str, Any]] = []
                for slot in slots:
                    model_path = slot.get("model") or slot.get("id") or ""
                    if not model_path:
                        continue
                    models.append(
                        {
                            "id": model_path,
                            "slots": [slot.get("id")] if slot.get("id") is not None else [],
                            "processing": bool(slot.get("is_processing")),
                            "source": "llama.cpp",
                        }
                    )
                return models
    except Exception:
        logger.debug("Could not read llama.cpp /slots", exc_info=True)

    try:
        with httpx.Client(timeout=10) as client:
            response = client.get(f"{base}/api/ps")
            if response.status_code == 200:
                payload = response.json()
                return [
                    {
                        "id": entry.get("name", ""),
                        "size": entry.get("size"),
                        "expires_at": entry.get("expires_at"),
                        "source": "ollama",
                    }
                    for entry in payload.get("models", [])
                ]
    except Exception:
        logger.debug("Could not read ollama /api/ps", exc_info=True)

    return []


def unload_local_model(base_url: str = "", model: str = "") -> dict[str, Any]:
    """Ask the local server to release the model weights.

    Returns a dict with ``ok`` and a human-readable ``detail``.
    """
    if not base_url:
        return {
            "ok": False,
            "detail": "No local provider is configured, so there is nothing to unload.",
        }

    base = _base(base_url)

    # Ollama: keep_alive 0 unloads the model immediately.
    try:
        with httpx.Client(timeout=30) as client:
            response = client.post(
                f"{base}/api/generate",
                json={
                    "model": model,
                    "keep_alive": 0,
                    "prompt": "",
                },
            )
            if response.status_code < 400:
                return {
                    "ok": True,
                    "detail": "Ollama unloaded the model.",
                    "provider": "ollama",
                }
    except Exception:
        logger.debug("Ollama unload probe failed", exc_info=True)

    # llama.cpp router: POST /unload
    try:
        with httpx.Client(timeout=30) as client:
            response = client.post(
                f"{base}/unload", json={"model": model} if model else {}
            )
            if response.status_code < 400:
                return {
                    "ok": True,
                    "detail": "llama.cpp unloaded the model.",
                    "provider": "llama.cpp",
                }
    except Exception:
        logger.debug("llama.cpp unload probe failed", exc_info=True)

    # A single-model llama-server holds its weights for the process lifetime;
    # there is nothing to unload over HTTP.
    return {
        "ok": False,
        "detail": (
            "This server keeps its model loaded for the process lifetime. "
            "Stop the llama-server process to free the GPU, or use a llama.cpp "
            "router started with --models-dir."
        ),
        "provider": "unknown",
    }


def maybe_unload(base_url: str, provider: str, auto_unload: bool, after_seconds: int) -> bool:
    """Unload the local model when it has been idle for too long.

    Returns True when an unload was actually performed.
    """
    if not auto_unload or provider not in ("local", "ollama"):
        return False

    idle = idle_seconds(base_url)
    if idle < after_seconds:
        return False

    result = unload_local_model(base_url)
    if result.get("ok"):
        logger.info("Auto-unloaded the local model after %ss idle", after_seconds)
        _last_used.pop(base_url, None)
        return True
    return False
