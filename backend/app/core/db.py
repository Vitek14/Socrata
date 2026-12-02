"""Database engine and session handling."""

from collections.abc import Iterator
from typing import Any

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlmodel import Session, SQLModel

from app.core.config import settings
from app import models  # noqa: F401  (ensure model metadata is registered)

_connect_args: dict[str, Any] = {}
_engine_kwargs: dict[str, Any] = {"pool_pre_ping": True}

if settings.database_url.startswith("sqlite"):
    _connect_args["check_same_thread"] = False
    _engine_kwargs.pop("pool_pre_ping")

engine: Engine = create_engine(
    settings.database_url,
    connect_args=_connect_args,
    **_engine_kwargs,
)


def create_db_and_tables() -> None:
    """Create missing tables and add any columns added since the last release."""
    SQLModel.metadata.create_all(engine)

    from app.core.migrations import apply_migrations

    apply_migrations(engine)


def get_db() -> Iterator[Session]:
    with Session(engine) as session:
        yield session
