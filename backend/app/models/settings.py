"""Runtime settings stored in the database.

A single row holds the LLM provider configuration, the document-extraction
configuration and the storage locations.  Environment variables remain the
source of truth for a fresh install; once the user saves settings in the UI,
the database wins.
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
    provider: str = Field(default="llamacpp", index=True)
    base_url: str = ""
    api_key: str = Field(default="", sa_column=Column(Text))
    model: str = ""
    # A model id typed by hand overrides whatever the provider reports.
    model_override: bool = Field(default=False)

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

    # --- Document extraction --------------------------------------------
    # Which extractor parses an uploaded PDF: docling, mineru or pymupdf.
    extractor: str = Field(default="docling", index=True)
    # Docling and MinerU have incompatible cache layouts. Keep each choice
    # even when the user switches extractors for a single upload.
    extractor_model_path: str = ""
    mineru_model_path: str = ""
    # Inference runner: "auto", "cpu", "cuda" or "vulkan".
    extractor_device: str = Field(default="auto")
    # minerU only: the parse tier ("flash", "basic", "standard", "advanced").
    mineru_tier: str = Field(default="flash")
    # minerU only: run its own local server instead of the remote service.
    mineru_local: bool = Field(default=True)
    # Read formulas with docling's formula model, so they arrive as LaTeX.
    formula_enrichment: bool = Field(default=False)

    # --- Socratic dialogue ----------------------------------------------
    # The language the questions are asked in: "auto" follows the document,
    # anything else is an ISO code ("ru") or a name ("Russian").
    socratic_language: str = Field(default="auto")
    # None inherits SOCRATIC_CONTEXT_CHARS until changed in Settings.
    context_chars: int | None = None

    # --- Storage --------------------------------------------------------
    # Where project files are written.  Empty means the storage volume.
    projects_dir: str = ""
    # Where the original uploaded PDF is kept.  Empty means inside the
    # project folder.
    documents_dir: str = ""

    updated_at: dt.datetime = Field(
        default_factory=lambda: dt.datetime.now(dt.UTC)
    )
