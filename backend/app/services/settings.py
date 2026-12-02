"""Runtime settings: resolve the effective LLM configuration.

The environment provides the defaults; the settings row (written by the
settings screen) overrides them.  ``llm_client`` reads its configuration from
here so that changing the model in the UI takes effect immediately.
"""

from __future__ import annotations

import datetime as dt
import logging
from dataclasses import dataclass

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
    openrouter_site_url: str = ""
    openrouter_site_name: str = ""

    @property
    def is_local(self) -> bool:
        return self.provider in ("local", "ollama")


def get_settings_row(db: Session) -> AppSettings:
    """Return the settings row, creating it from the environment if needed."""
    row = db.get(AppSettings, 1)
    if row is not None:
        return row

    row = AppSettings(
        id=1,
        provider="local",
        base_url=env_settings.llm_base_url,
        api_key=env_settings.llm_api_key,
        model=env_settings.llm_model,
        model_id="",
        auto_unload=False,
        unload_after_seconds=60,
        vector_search_enabled=True,
        embedding_model="default",
        retrieval_top_k=6,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def effective_config(db: Session) -> LlmConfig:
    """The configuration actually in use, after applying stored overrides."""
    row = get_settings_row(db)
    return LlmConfig(
        provider=row.provider,
        base_url=row.base_url or env_settings.llm_base_url,
        api_key=row.api_key or env_settings.llm_api_key,
        model=row.model or env_settings.llm_model,
        openrouter_site_url=env_settings.openrouter_site_url,
        openrouter_site_name=env_settings.openrouter_site_name,
    )


def save_settings(db: Session, values: dict[str, object]) -> AppSettings:
    """Update the settings row and reset the cached LLM client."""
    row = get_settings_row(db)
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
