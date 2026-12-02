"""Runtime settings stored in the database.

A single row holds the LLM provider configuration.  Environment variables
remain the source of truth for a fresh install; once the user saves settings
in the UI, the database wins.
"""

from __future__ import annotations

import datetime as dt

from sqlalchemy import Column, Text
from sqlmodel import Field, SQLModel


class AppSettings(SQLModel, table=True):
    """Singleton row (id = 1) holding the runtime configuration."""

    __tablename__ = "app_settings"

    id: int = Field(default=1, primary_key=True)

    # --- LLM provider ---------------------------------------------------
    provider: str = Field(default="local", index=True)
    base_url: str = ""
    api_key: str = Field(default="", sa_column=Column(Text))
    model: str = ""
    # Model id from the catalogue, used to restore the picker's selection.
    model_id: str = ""

    # --- Local model management -----------------------------------------
    # Unload the local model when it is idle, so the GPU is freed.
    auto_unload: bool = Field(default=False)
    # Seconds of inactivity before an idle local model is unloaded.
    unload_after_seconds: int = 60

    # --- Retrieval ------------------------------------------------------
    # Use the vector index to build the dialogue context instead of
    # truncating the chapter text.
    vector_search_enabled: bool = Field(default=True)
    embedding_model: str = Field(default="default")
    retrieval_top_k: int = 6

    updated_at: dt.datetime = Field(
        default_factory=lambda: dt.datetime.now(dt.UTC)
    )
