"""Settings endpoints: provider, model, retrieval and local model management."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session

from app.core.db import get_db
from app.schemas import SettingsOut, SettingsUpdate
from app.services import llm_client
from app.services import settings as settings_service
from app.services.model_catalogue import PROVIDER_PRESETS, all_models, find_model
from app.services.model_manager import (
    list_local_models,
    unload_local_model,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/settings", tags=["settings"])


@router.get("", response_model=SettingsOut)
def get_settings(db: Session = Depends(get_db)) -> SettingsOut:
    row = settings_service.get_settings_row(db)
    return SettingsOut(
        provider=row.provider,
        base_url=row.base_url,
        api_key_set=bool(row.api_key),
        model=row.model,
        model_id=row.model_id,
        auto_unload=row.auto_unload,
        unload_after_seconds=row.unload_after_seconds,
        vector_search_enabled=row.vector_search_enabled,
        embedding_model=row.embedding_model,
        retrieval_top_k=row.retrieval_top_k,
        updated_at=row.updated_at,
    )


@router.put("", response_model=SettingsOut)
def update_settings(
    payload: SettingsUpdate, db: Session = Depends(get_db)
) -> SettingsOut:
    values = payload.model_dump(exclude_none=True)

    # Clearing the API key needs an explicit empty string.
    if "api_key" in values and values["api_key"] == "":
        values["api_key"] = ""

    row = settings_service.save_settings(db, values)
    return SettingsOut(
        provider=row.provider,
        base_url=row.base_url,
        api_key_set=bool(row.api_key),
        model=row.model,
        model_id=row.model_id,
        auto_unload=row.auto_unload,
        unload_after_seconds=row.unload_after_seconds,
        vector_search_enabled=row.vector_search_enabled,
        embedding_model=row.embedding_model,
        retrieval_top_k=row.retrieval_top_k,
        updated_at=row.updated_at,
    )


@router.get("/models")
def list_catalogue() -> dict[str, object]:
    """Every model the user can pick, with links to get the weights."""
    return {
        "providers": PROVIDER_PRESETS,
        "models": [
            {
                "id": entry.id,
                "name": entry.name,
                "provider": entry.provider,
                "family": entry.family,
                "parameters": entry.parameters,
                "size_hint": entry.size_hint,
                "context_hint": entry.context_hint,
                "notes": entry.notes,
                "download_url": entry.download_url,
                "download_command": entry.download_command,
                "cloud_id": entry.cloud_id,
                "tags": entry.tags,
            }
            for entry in all_models()
        ],
    }


@router.get("/available-models")
def available_models(db: Session = Depends(get_db)) -> dict[str, object]:
    """Models the currently configured provider actually exposes."""
    try:
        models = llm_client.get_client().models.list()
    except Exception as exc:
        raise HTTPException(
            status_code=502, detail=f"Could not reach the LLM provider: {exc}"
        ) from exc
    return {
        "data": [model.id for model in getattr(models, "data", [])],
        "configured_model": llm_client.model_name(),
    }


@router.get("/local-models")
def local_models(db: Session = Depends(get_db)) -> dict[str, object]:
    """Models the local provider currently has loaded."""
    row = settings_service.get_settings_row(db)
    return {"data": list_local_models(row.base_url)}


@router.post("/unload")
def unload(db: Session = Depends(get_db)) -> dict[str, object]:
    """Unload the local model so the GPU is freed."""
    row = settings_service.get_settings_row(db)
    result = unload_local_model(row.base_url, row.model)
    if not result.get("ok"):
        raise HTTPException(status_code=502, detail=result.get("detail", "Unload failed"))
    return result


@router.post("/apply-catalogue/{model_id}")
def apply_catalogue(
    model_id: str, db: Session = Depends(get_db)
) -> SettingsOut:
    """Select a catalogue entry: sets the provider and the model id."""
    entry = find_model(model_id)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"Unknown model '{model_id}'")

    preset = PROVIDER_PRESETS.get(entry.provider, {})
    values: dict[str, object] = {
        "provider": entry.provider,
        "model": entry.cloud_id or entry.id,
        "model_id": entry.id,
    }
    if preset.get("base_url"):
        values["base_url"] = preset["base_url"]

    row = settings_service.save_settings(db, values)
    return SettingsOut(
        provider=row.provider,
        base_url=row.base_url,
        api_key_set=bool(row.api_key),
        model=row.model,
        model_id=row.model_id,
        auto_unload=row.auto_unload,
        unload_after_seconds=row.unload_after_seconds,
        vector_search_enabled=row.vector_search_enabled,
        embedding_model=row.embedding_model,
        retrieval_top_k=row.retrieval_top_k,
        updated_at=row.updated_at,
    )
