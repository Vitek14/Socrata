"""Runtime settings: resolve the effective configuration.

The environment provides the defaults; the settings row (written by the
settings screen) overrides them.  ``llm_client`` reads its configuration from
here so that changing the model in the UI takes effect immediately.
"""

from __future__ import annotations

import datetime as dt
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlmodel import Session

from app.core.config import settings as env_settings
from app.models import AppSettings

logger = logging.getLogger(__name__)


@dataclass
class LlmConfig:
    provider: str
    base_url: str
    api_key: str
    model: str
    model_override: bool = False
    openrouter_site_url: str = ""
    openrouter_site_name: str = ""

    @property
    def is_local(self) -> bool:
        return self.provider in ("local", "llamacpp", "ollama")


def get_settings_row(db: Session) -> AppSettings:
    """Return the settings row, creating it from the environment if needed."""
    row = db.get(AppSettings, 1)
    if row is not None:
        return row

    row = AppSettings(
        id=1,
        provider="llamacpp",
        base_url=env_settings.llm_base_url,
        api_key=env_settings.llm_api_key,
        model=env_settings.llm_model,
        model_override=False,
        auto_unload=False,
        unload_after_seconds=60,
        vector_search_enabled=True,
        embedding_model="default",
        retrieval_top_k=6,
        extractor=env_settings.extractor,
        extractor_model_path=env_settings.extractor_model_path if env_settings.extractor != "mineru" else "",
        mineru_model_path=env_settings.extractor_model_path if env_settings.extractor == "mineru" else "",
        extractor_device=env_settings.extractor_device,
        mineru_tier=env_settings.mineru_tier,
        mineru_local=True,
        socratic_language=env_settings.socratic_language,
        formula_enrichment=env_settings.extractor_formula_enrichment,
        projects_dir="",
        documents_dir="",
    )
    from sqlalchemy.exc import IntegrityError

    db.add(row)
    try:
        db.commit()
    except IntegrityError:
        # Health and capabilities can race to initialise the singleton when
        # the desktop opens a brand new library.
        db.rollback()
        existing = db.get(AppSettings, 1)
        if existing is None:
            raise
        return existing
    db.refresh(row)
    return row


def effective_config(db: Session) -> LlmConfig:
    """The configuration actually in use, after applying stored overrides."""
    row = get_settings_row(db)
    return LlmConfig(
        provider=row.provider,
        base_url=row.base_url or env_settings.llm_base_url,
        api_key=row.api_key or "",
        model=row.model or env_settings.llm_model,
        model_override=row.model_override,
        openrouter_site_url=env_settings.openrouter_site_url,
        openrouter_site_name=env_settings.openrouter_site_name,
    )


def save_settings(db: Session, values: dict[str, object]) -> AppSettings:
    """Update the settings row and reset the cached LLM client."""
    row = get_settings_row(db)
    # A saved secret belongs only to the endpoint it was entered for.
    if (values.get('provider') not in (None, row.provider)
            or values.get('base_url') not in (None, row.base_url)):
        row.api_key = ""
    for key, value in values.items():
        if value is None:
            continue
        if not hasattr(row, key):
            continue
        setattr(row, key, value)

    row.updated_at = dt.datetime.now(dt.UTC)
    db.add(row)
    db.commit()
    db.refresh(row)

    from app.services import llm_client

    llm_client.reset_client()
    return row


def projects_root(storage_dir: Path) -> Path:
    """Where project folders are written."""
    row_dir = ""
    try:
        from app.core.db import Session as SQLModelSession
        from app.core.db import engine

        with SQLModelSession(engine) as db:
            row_dir = get_settings_row(db).projects_dir
    except Exception:
        logger.debug("Could not read the projects directory setting", exc_info=True)

    if row_dir:
        path = Path(row_dir)
        path.mkdir(parents=True, exist_ok=True)
        return path
    return storage_dir / "projects"


def documents_root(storage_dir: Path) -> Path:
    """Where original PDFs are kept."""
    row_dir = ""
    try:
        from app.core.db import Session as SQLModelSession
        from app.core.db import engine

        with SQLModelSession(engine) as db:
            row_dir = get_settings_row(db).documents_dir
    except Exception:
        logger.debug("Could not read the documents directory setting", exc_info=True)

    if row_dir:
        path = Path(row_dir)
        path.mkdir(parents=True, exist_ok=True)
        return path
    return projects_root(storage_dir) / "documents"


def extraction_config(db: Session, extractor: str | None = None) -> Any:
    """The document-extraction configuration for this run."""
    from app.services import extraction

    row = get_settings_row(db)
    selected = extractor or row.extractor
    return extraction.ExtractionConfig(
        extractor=selected,
        model_path=row.mineru_model_path if selected == "mineru" else row.extractor_model_path,
        device=row.extractor_device,
        mineru_tier=row.mineru_tier,
        mineru_local=row.mineru_local,
        formula_enrichment=row.formula_enrichment,
    )
