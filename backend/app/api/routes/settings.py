"""Settings endpoints: provider, model, extraction, storage and diagnostics."""

from __future__ import annotations

import logging
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session

from app.core.config import settings as env_settings
from app.core.db import get_db
from app.schemas import SettingsOut, SettingsUpdate
from app.services import llm_client
from app.services import providers
from app.services import settings as settings_service
from app.services import extraction as extraction_service
from app.services import extractor_info
from app.services import runtime
from app.services.extraction import detect_devices, mineru_available
from app.services.model_manager import list_local_models, unload_local_model

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/settings", tags=["settings"])


def _to_out(row) -> SettingsOut:
    return SettingsOut(
        provider=row.provider,
        base_url=row.base_url,
        api_key_set=bool(row.api_key),
        model=row.model,
        model_override=row.model_override,
        auto_unload=row.auto_unload,
        unload_after_seconds=row.unload_after_seconds,
        vector_search_enabled=row.vector_search_enabled,
        embedding_model=row.embedding_model,
        retrieval_top_k=row.retrieval_top_k,
        extractor=row.extractor,
        extractor_model_path=row.extractor_model_path,
        extractor_device=row.extractor_device,
        mineru_tier=row.mineru_tier,
        mineru_local=row.mineru_local,
        projects_dir=row.projects_dir,
        documents_dir=row.documents_dir,
        updated_at=row.updated_at,
    )


@router.get("", response_model=SettingsOut)
def get_settings(db: Session = Depends(get_db)) -> SettingsOut:
    return _to_out(settings_service.get_settings_row(db))


@router.put("", response_model=SettingsOut)
def update_settings(
    payload: SettingsUpdate, db: Session = Depends(get_db)
) -> SettingsOut:
    values = payload.model_dump(exclude_none=True)
    row = settings_service.save_settings(db, values)
    return _to_out(row)


@router.get("/capabilities")
def capabilities() -> dict[str, object]:
    """What this machine can actually do."""
    devices = detect_devices()
    mineru_python = env_settings.mineru_python or extraction_service.default_mineru_python()
    mineru_ok = mineru_available(mineru_python)
    return {
        "devices": devices.as_dict(),
        "mineru_available": mineru_ok,
        "mineru_python": mineru_python,
        "mineru_detail": (
            "MinerU's environment was found."
            if mineru_ok
            else (
                f"MinerU's Python was not found at {mineru_python}. It runs "
                "outside the container, so it only works when the backend runs "
                "natively."
            )
        ),
        "extractors": ["docling", "mineru"],
        "default_extractor": "docling",
        "extractor_info": [
            info.as_dict()
            for info in extractor_info.all_extractors(
                env_settings.extractor_model_path, mineru_python
            )
        ],
        "storage_dir": str(env_settings.storage_dir),
        "backend_url": str(env_settings.backend_public_url),
    }


@router.get("/runtime")
def runtime_status() -> dict[str, object]:
    """What extraction libraries are installed, and what is missing."""
    return {
        "status": runtime.status().as_dict(),
        "builds": runtime.available_builds(),
    }


@router.post("/runtime/install")
def runtime_install(payload: dict) -> dict[str, object]:
    """Download the extraction libraries for a build.

    They go into the app's own folder, so nothing is installed
    system-wide.  The app has to be restarted afterwards.
    """
    build_id = str(payload.get("build") or "cpu")
    if build_id not in runtime.BUILDS:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown build '{build_id}'.",
        )

    result = runtime.install(build_id)
    return {**result, "status": runtime.status(build_id).as_dict()}


@router.post("/runtime/remove")
def runtime_remove() -> dict[str, object]:
    """Remove the installed extraction libraries."""
    result = runtime.remove()
    return {**result, "status": runtime.status().as_dict()}


@router.get("/available-models")
def available_models(db: Session = Depends(get_db)) -> dict[str, object]:
    """Models the currently configured provider exposes."""
    config = settings_service.effective_config(db)
    result = providers.discover_models(
        config.provider, config.base_url, config.api_key
    )
    return {
        "ok": result.ok,
        "detail": result.detail,
        "endpoint": result.endpoint,
        "data": [model.as_dict() for model in result.models],
        "configured_model": llm_client.model_name(),
        "model_override": config.model_override,
    }


@router.post("/discover-models")
def discover_models(payload: dict, db: Session = Depends(get_db)) -> dict[str, object]:
    """Ask a provider which models it has.  A hand-typed id overrides this."""
    config = settings_service.effective_config(db)
    provider = str(payload.get("provider") or config.provider)
    base_url = str(payload.get("base_url") or config.base_url)
    api_key = str(payload.get("api_key") or config.api_key)

    result = providers.discover_models(provider, base_url, api_key)
    return {
        "ok": result.ok,
        "detail": result.detail,
        "endpoint": result.endpoint,
        "data": [model.as_dict() for model in result.models],
    }


@router.post("/test-connection")
def test_connection(payload: dict, db: Session = Depends(get_db)) -> dict[str, object]:
    """Send a tiny completion to the provider to prove the link works."""
    config = settings_service.effective_config(db)
    provider = str(payload.get("provider") or config.provider)
    base_url = str(payload.get("base_url") or config.base_url)
    api_key = str(payload.get("api_key") or config.api_key)
    model = str(payload.get("model") or config.model)

    if provider == "ollama_cloud":
        # The hosted service speaks the OpenAI-compatible API at /v1.
        base_url = providers.PROVIDER_BASE_URLS["ollama_cloud"]

    # Use the values under test rather than the stored ones.
    from app.services import settings as settings_module

    original = settings_module.effective_config
    settings_module.effective_config = lambda _db: settings_module.LlmConfig(
        provider=provider,
        base_url=base_url,
        api_key=api_key,
        model=model,
        model_override=bool(payload.get("model_override")),
    )
    llm_client.reset_client()
    try:
        result = providers.test_connection(provider, base_url, model, api_key)
    finally:
        settings_module.effective_config = original
        llm_client.reset_client()

    return result


@router.get("/browse")
def browse(
    path: str = "",
    show_files: bool = False,
) -> dict[str, object]:
    """List the folders under a path, so the UI can pick one.

    The web app has no access to the file system, so the browser asks the
    backend what is there.  A desktop build can use a native dialog instead.
    """
    from pathlib import Path

    if not path:
        # Start from a sensible place: the configured storage, then the
        # drives that exist on this machine.
        root = Path(env_settings.storage_dir)
        candidates = [root]
        for letter in "CDEFG":
            drive = Path(f"{letter}:/")
            if drive.exists():
                candidates.append(drive)
        return {
            "path": "",
            "parent": None,
            "directories": [
                {"name": str(candidate), "path": str(candidate)}
                for candidate in candidates
                if candidate.exists()
            ],
            "files": [],
        }

    target = Path(path).expanduser()
    if not target.exists() or not target.is_dir():
        raise HTTPException(
            status_code=404, detail=f"{target} is not a folder that exists."
        )

    directories: list[dict[str, str]] = []
    files: list[dict[str, str]] = []
    try:
        for entry in sorted(target.iterdir(), key=lambda p: p.name.lower()):
            if entry.is_dir():
                directories.append({"name": entry.name, "path": str(entry)})
            elif show_files and entry.is_file():
                files.append({"name": entry.name, "path": str(entry)})
    except PermissionError:
        raise HTTPException(
            status_code=403, detail=f"{target} cannot be read."
        ) from None

    parent = str(target.parent) if target.parent != target else None
    return {
        "path": str(target),
        "parent": parent,
        "directories": directories,
        "files": files,
    }


@router.post("/extractor/download")
def download_extractor_models(payload: dict) -> dict[str, object]:
    """Fetch an extractor's models now, instead of waiting for the first run.

    The models go into the extractor's own cache, or into the directory set
    as the model path.
    """
    from app.services import extractor_info

    extractor = str(payload.get("extractor") or "docling")
    model_path = str(payload.get("model_path") or "")

    if extractor == "mineru":
        raise HTTPException(
            status_code=400,
            detail=(
                "MinerU downloads its own models when it runs. Start a parse "
                "with MinerU selected and the weights will be fetched."
            ),
        )

    target = Path(model_path) if model_path else extractor_info.docling_cache_dir()
    target.mkdir(parents=True, exist_ok=True)

    try:
        from docling.models.layout_model import LayoutModel

        downloaded = LayoutModel.download_models(target, progress=False)
    except Exception as exc:
        raise HTTPException(
            status_code=502, detail=f"Could not fetch the models: {exc}"
        ) from exc

    return {
        "ok": True,
        "extractor": extractor,
        "path": str(downloaded),
        "detail": f"The models are in {downloaded}.",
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
