"""Pydantic request/response schemas."""

from __future__ import annotations

import datetime as dt
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --- Projects -----------------------------------------------------------
class ProjectCreate(BaseModel):
    title: str | None = None


class ProjectBrief(ORMModel):
    id: int
    title: str
    source_filename: str
    status: str
    error: str | None = None
    page_count: int
    indexed_chunks: int = 0
    indexed_at: dt.datetime | None = None
    created_at: dt.datetime


class ProjectDetail(ProjectBrief):
    outline: list[dict[str, Any]] = Field(default_factory=list)
    chapters: list["ChapterOut"] = Field(default_factory=list)
    images: list["ImageOut"] = Field(default_factory=list)
    plan: "PlanOut | None" = None
    sessions: list["ReadingSessionOut"] = Field(default_factory=list)
    gaps: list["KnowledgeGapOut"] = Field(default_factory=list)


# --- Chapters / images --------------------------------------------------
class ChapterOut(ORMModel):
    id: int
    project_id: int
    index: int
    title: str
    start_page: int
    end_page: int
    text: str
    headings: list[dict[str, Any]] = Field(default_factory=list)
    learning_objectives: list[str] = Field(default_factory=list)


class ImageOut(ORMModel):
    id: int
    project_id: int
    chapter_id: int | None = None
    page_number: int
    bbox: list[float] = Field(default_factory=list)
    path: str
    url: str = ""
    caption: str = ""


# --- Plan ---------------------------------------------------------------
class PlanRequest(BaseModel):
    chunk_size: str = Field(default="medium", pattern="^(small|medium|large)$")
    pace: str | None = Field(default=None, description="Optional pace hint, e.g. '30 min per session'")


class PlanSessionOut(ORMModel):
    id: int
    order: int
    title: str
    chapter_indexes: list[int] = Field(default_factory=list)
    chapter_ids: list[int] = Field(default_factory=list)
    page_start: int = 0
    page_end: int = 0
    estimated_minutes: int = 30
    objectives: list[str] = Field(default_factory=list)


class PlanOut(ORMModel):
    id: int
    project_id: int
    chunk_size: str
    model: str = ""
    created_at: dt.datetime
    sessions: list[PlanSessionOut] = Field(default_factory=list)


# --- Sessions -----------------------------------------------------------
class ReadingSessionCreate(BaseModel):
    plan_session_id: int | None = None


class ReadingSessionOut(ORMModel):
    id: int
    project_id: int
    plan_session_id: int
    chapter_id: int
    status: str
    current_turn: int
    summary: str = ""
    created_at: dt.datetime
    chapter: ChapterOut | None = None
    plan_session: PlanSessionOut | None = None
    # Objectives the student has already demonstrated, so the UI can restore
    # its state after a reload.
    covered_objectives: list[str] = Field(default_factory=list)


class SocraticStartRequest(BaseModel):
    max_turns: int | None = Field(default=None, ge=1, le=20)


class SocraticReplyRequest(BaseModel):
    content: str = Field(min_length=1)


class SocraticMessageOut(ORMModel):
    id: int
    role: str
    content: str
    turn: int
    kind: str
    created_at: dt.datetime


# --- Knowledge gaps -----------------------------------------------------
class GapCreate(BaseModel):
    text: str = Field(min_length=1)
    detail: str = ""
    chapter_id: int | None = None
    session_id: int | None = None


class KnowledgeGapOut(ORMModel):
    id: int
    project_id: int
    chapter_id: int | None = None
    session_id: int | None = None
    text: str
    detail: str = ""
    source: str
    resolved: bool
    created_at: dt.datetime
    chapter_title: str | None = None


class GapUpdate(BaseModel):
    resolved: bool | None = None
    text: str | None = None
    detail: str | None = None


# --- Settings ------------------------------------------------------------
class SettingsOut(BaseModel):
    provider: str
    base_url: str
    api_key_set: bool
    model: str
    model_override: bool
    auto_unload: bool
    unload_after_seconds: int
    vector_search_enabled: bool
    embedding_model: str
    retrieval_top_k: int
    extractor: str
    extractor_model_path: str
    extractor_device: str
    mineru_tier: str
    mineru_local: bool
    formula_enrichment: bool
    socratic_language: str
    projects_dir: str
    documents_dir: str
    updated_at: dt.datetime


class SettingsUpdate(BaseModel):
    provider: str | None = None
    base_url: str | None = None
    api_key: str | None = None
    model: str | None = None
    model_override: bool | None = None
    auto_unload: bool | None = None
    unload_after_seconds: int | None = Field(default=None, ge=0, le=3600)
    vector_search_enabled: bool | None = None
    embedding_model: str | None = None
    retrieval_top_k: int | None = Field(default=None, ge=1, le=32)
    extractor: str | None = None
    extractor_model_path: str | None = None
    extractor_device: str | None = None
    mineru_tier: str | None = None
    mineru_local: bool | None = None
    formula_enrichment: bool | None = None
    socratic_language: str | None = None
    projects_dir: str | None = None
    documents_dir: str | None = None


ProjectDetail.model_rebuild()
