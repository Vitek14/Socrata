"""Socrata backend entrypoint."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from collections.abc import AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pathlib import Path

from app.api.routes import (
    anki,
    llm,
    progress,
    projects,
    sessions,
    settings as settings_routes,
)
from app.core.config import API_VERSION, settings
from app.core.db import create_db_and_tables

logging.basicConfig(
    level=logging.DEBUG if settings.debug else logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("socrata")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings.storage_dir.mkdir(parents=True, exist_ok=True)
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    settings.media_root.mkdir(parents=True, exist_ok=True)
    _add_runtime_libraries()
    create_db_and_tables()
    logger.info("Socrata backend ready (storage=%s)", settings.storage_dir)
    yield


def _add_runtime_libraries() -> None:
    """Put the installed extraction libraries on the path.

    The app installs torch into its own folder, one folder per build.  It
    has to be on the path before anything imports it, which is why this
    happens at startup rather than at the point of use.
    """
    import sys

    from app.services import runtime

    # A install that did not finish leaves a folder behind.  This is the
    # only moment it can be removed, before anything has loaded from it.
    discarded = runtime.cleanup()
    if discarded:
        logger.info("discarded unfinished libraries: %s", ", ".join(discarded))

    root = runtime.library_dir()
    target = runtime.site_packages(root)
    if not target.is_dir():
        return

    for path in (str(target), str(root)):
        if path not in sys.path:
            sys.path.insert(0, path)

    logger.info("the extraction libraries are loaded from %s", target)


app = FastAPI(
    title="Socrata API",
    description="Local-first study companion: parse a PDF, plan it, and be questioned on it.",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(projects.router)
app.include_router(sessions.router)
app.include_router(llm.router)
app.include_router(settings_routes.router)
app.include_router(progress.router)
app.include_router(anki.router)


@app.get("/api/health", tags=["meta"])
def health() -> dict[str, object]:
    return {
        "status": "ok",
        "app": settings.app_name,
        "api_version": API_VERSION,
        "library_dir": str(_library_dir()),
        "llm_base_url": settings.llm_base_url,
        "llm_model": settings.llm_model or None,
        "llm_configured": _llm_ready()[0],
        "llm_detail": _llm_ready()[1],
    }


def _llm_ready() -> tuple[bool, str]:
    from app.services import llm_client

    return llm_client.readiness()


def _library_dir() -> Path:
    from app.services import runtime

    return runtime.library_dir()


app.mount(
    settings.media_base_url,
    StaticFiles(directory=str(settings.media_root)),
    name="media",
)
