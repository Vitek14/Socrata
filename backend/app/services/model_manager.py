"""Managing the local model server: listing what is loaded and releasing it.

Different local servers expose this differently, so each is probed:

* **llama.cpp** — ``/props`` reports the loaded model and whether the server
  is sleeping.  A server started with ``--sleep-idle-seconds N`` releases the
  GPU on its own; otherwise the model stays resident until the process exits.
  The llama.cpp *router* (``--models-dir``) additionally exposes ``/unload``.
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

    # llama.cpp: /props carries the loaded model and its state.
    try:
        with httpx.Client(timeout=10) as client:
            response = client.get(f"{base}/props")
            if response.status_code == 200:
                props = response.json()
                alias = props.get("model_alias") or props.get("model_path")
                if not alias:
                    return []
                return [
                    {
                        "id": alias,
                        "source": "llama.cpp",
                        "sleeping": bool(props.get("is_sleeping")),
                        "processing": False,
                    }
                ]
    except Exception:
        logger.debug("Could not read llama.cpp /props", exc_info=True)

    # Ollama: /api/ps lists the models held in memory.
    try:
        with httpx.Client(timeout=10) as client:
            response = client.get(f"{base}/api/ps")
            if response.status_code == 200:
                payload = response.json()
                return [
                    {
                        "id": entry.get("name", ""),
                        "source": "ollama",
                        "size": entry.get("size"),
                        "expires_at": entry.get("expires_at"),
                        "sleeping": False,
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

    # llama.cpp router: POST /unload (only present with --models-dir).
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

    # Ollama: keep_alive 0 unloads the model immediately.
    try:
        with httpx.Client(timeout=30) as client:
            response = client.post(
                f"{base}/api/generate",
                json={"model": model, "keep_alive": 0, "prompt": ""},
            )
            if response.status_code < 400:
                return {
                    "ok": True,
                    "detail": "Ollama unloaded the model.",
                    "provider": "ollama",
                }
    except Exception:
        logger.debug("Ollama unload probe failed", exc_info=True)

    # A single-model llama-server holds its weights for the process lifetime.
    return {
        "ok": False,
        "detail": (
            "This server keeps its model loaded for the process lifetime. "
            "Stop the llama-server process to free the GPU, or start it with "
            "--sleep-idle-seconds so it releases the GPU on its own."
        ),
        "provider": "unknown",
    }


def maybe_unload(
    base_url: str, provider: str, auto_unload: bool, after_seconds: int
) -> bool:
    """Release the local model when it has been idle for too long.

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

    logger.debug("Auto-unload not possible: %s", result.get("detail"))
    return False
