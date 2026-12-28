"""SQLModel entities for Socrata."""

from __future__ import annotations

import datetime as dt
from typing import Any

from sqlalchemy import Column, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.types import JSON
from sqlmodel import Field, SQLModel


def _json_column() -> Any:
    """JSONB on PostgreSQL, generic JSON elsewhere."""
    return Column(JSON().with_variant(JSONB(), "postgresql"))


class TimestampMixin(SQLModel):
    created_at: dt.datetime = Field(default_factory=lambda: dt.datetime.now(dt.UTC))


class Project(TimestampMixin, table=True):
    __tablename__ = "projects"

    id: int | None = Field(default=None, primary_key=True)
    title: str = Field(index=True)
    source_filename: str
    stored_filename: str
    status: str = Field(default="parsing", index=True)
    error: str | None = Field(default=None)
    page_count: int = Field(default=0)
    # Vector index state: how many passages are indexed, and when.
    indexed_chunks: int = Field(default=0)
    indexed_at: dt.datetime | None = Field(default=None)
    # Full parsed document structure (sections, headings, per-page text).
    parsed_content: dict[str, Any] = Field(default_factory=dict, sa_column=_json_column())
    # Table of contents / headings extracted by the parser.
    outline: list[dict[str, Any]] = Field(default_factory=list, sa_column=_json_column())

    @property
    def source_kind(self) -> str:
        return "pdf" if self.source_filename else "topic"

    @property
    def media_dir(self) -> str:
        return f"{self.id}"


class Chapter(TimestampMixin, table=True):
    __tablename__ = "chapters"

    id: int | None = Field(default=None, primary_key=True)
    project_id: int = Field(foreign_key="projects.id", index=True)
    index: int
    title: str
    start_page: int
    end_page: int
    text: str = Field(default="", sa_column=Column(Text))
    headings: list[dict[str, Any]] = Field(default_factory=list, sa_column=_json_column())
    learning_objectives: list[str] = Field(default_factory=list, sa_column=_json_column())


class ImageAsset(TimestampMixin, table=True):
    __tablename__ = "images"

    id: int | None = Field(default=None, primary_key=True)
    project_id: int = Field(foreign_key="projects.id", index=True)
    chapter_id: int | None = Field(default=None, foreign_key="chapters.id")
    page_number: int
    bbox: list[float] = Field(default_factory=list, sa_column=_json_column())
    path: str
    caption: str = ""


class LearningPlan(TimestampMixin, table=True):
    __tablename__ = "learning_plans"

    id: int | None = Field(default=None, primary_key=True)
    project_id: int = Field(foreign_key="projects.id", index=True)
    chunk_size: str = "medium"
    raw_response: str = Field(default="", sa_column=Column(Text))
    model: str = ""


class PlanSession(TimestampMixin, table=True):
    __tablename__ = "plan_sessions"

    id: int | None = Field(default=None, primary_key=True)
    plan_id: int = Field(foreign_key="learning_plans.id", index=True)
    project_id: int = Field(foreign_key="projects.id", index=True)
    order: int
    title: str
    chapter_indexes: list[int] = Field(default_factory=list, sa_column=_json_column())
    chapter_ids: list[int] = Field(default_factory=list, sa_column=_json_column())
    page_start: int = 0
    page_end: int = 0
    estimated_minutes: int = 30
    objectives: list[str] = Field(default_factory=list, sa_column=_json_column())
    # Concatenated text of the chapters covered by this session.
    text: str = Field(default="", sa_column=Column(Text))


class ReadingSession(TimestampMixin, table=True):
    __tablename__ = "reading_sessions"

    id: int | None = Field(default=None, primary_key=True)
    project_id: int = Field(foreign_key="projects.id", index=True)
    plan_session_id: int = Field(foreign_key="plan_sessions.id", index=True)
    chapter_id: int = Field(foreign_key="chapters.id")
    status: str = Field(default="in_progress", index=True)
    current_turn: int = 0
    summary: str = Field(default="", sa_column=Column(Text))
    completed_at: dt.datetime | None = Field(default=None)


class SocraticMessage(TimestampMixin, table=True):
    __tablename__ = "socratic_messages"

    id: int | None = Field(default=None, primary_key=True)
    session_id: int = Field(foreign_key="reading_sessions.id", index=True)
    role: str
    content: str = Field(default="", sa_column=Column(Text))
    turn: int = 0
    kind: str = "question"  # question | answer | closing | note


class KnowledgeGap(TimestampMixin, table=True):
    __tablename__ = "knowledge_gaps"

    id: int | None = Field(default=None, primary_key=True)
    project_id: int = Field(foreign_key="projects.id", index=True)
    chapter_id: int | None = Field(default=None, foreign_key="chapters.id")
    session_id: int | None = Field(default=None, foreign_key="reading_sessions.id")
    text: str
    detail: str = Field(default="", sa_column=Column(Text))
    source: str = Field(default="manual", index=True)  # manual | detected
    resolved: bool = Field(default=False, index=True)
