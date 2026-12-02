"""Socrata backend entrypoint."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from collections.abc import AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.routes import llm, projects, sessions, settings as settings_routes
from app.core.config import settings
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
    create_db_and_tables()
    logger.info("Socrata backend ready (storage=%s)", settings.storage_dir)
    yield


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


@app.get("/api/health", tags=["meta"])
def health() -> dict[str, object]:
    return {
        "status": "ok",
        "app": settings.app_name,
        "llm_base_url": settings.llm_base_url,
        "llm_model": settings.llm_model or None,
    }


app.mount(
    settings.media_base_url,
    StaticFiles(directory=str(settings.media_root)),
    name="media",
)
