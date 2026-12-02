"""LLM connectivity and configuration endpoints."""

from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException

from app.core.config import settings
from app.services import llm_client

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/llm", tags=["llm"])


@router.get("/config")
def llm_config() -> dict[str, object]:
    """The LLM settings the backend is using (secrets are masked)."""
    key = settings.llm_api_key
    return {
        "base_url": settings.llm_base_url,
        "model": llm_client.model_name(),
        "api_key_set": bool(key),
        "api_key_preview": f"{key[:6]}…{key[-4:]}" if len(key) > 12 else ("set" if key else ""),
        "openrouter_site_url": settings.openrouter_site_url or None,
        "openrouter_site_name": settings.openrouter_site_name or None,
        "timeout_seconds": settings.llm_timeout,
        "max_tokens": settings.llm_max_tokens,
    }


@router.get("/models")
def list_models() -> dict[str, object]:
    """List the models the configured provider exposes."""
    try:
        models = llm_client.get_client().models.list()
    except Exception as exc:
        raise HTTPException(
            status_code=502, detail=f"Could not reach the LLM provider: {exc}"
        ) from exc
    return {"data": [model.id for model in getattr(models, "data", [])]}


@router.get("/ping")
def ping() -> dict[str, object]:
    """Send a short completion to verify the provider actually answers."""
    try:
        response = llm_client.chat_completion(
            [
                {"role": "user", "content": "ping"},
            ],
            temperature=0.0,
            max_tokens=200,
        )
        message = response.choices[0].message
        # Reasoning models put their chain of thought in a separate field.
        # Prefer the plain answer; fall back to the reasoning only when
        # there is no answer at all.
        text = (getattr(message, "content", None) or "").strip()
        if not text:
            text = (getattr(message, "reasoning_content", None) or "").strip()
    except Exception as exc:
        raise HTTPException(
            status_code=502, detail=f"LLM provider did not answer: {exc}"
        ) from exc
    return {"ok": True, "reply": text[:200], "model": llm_client.model_name()}
