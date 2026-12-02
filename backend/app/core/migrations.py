"""Lightweight schema migrations.

``create_all`` only creates missing tables; it never adds a column to a table
that already exists.  When a model gains a field, the column has to be added
to the live database, so the few known additions are applied here on startup.

This is deliberately small: it is not a replacement for Alembic, which is
configured for teams that prefer versioned migrations.
"""

from __future__ import annotations

import logging

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

logger = logging.getLogger(__name__)


# (table, column, DDL type)
ADDED_COLUMNS: list[tuple[str, str, str]] = [
    ("projects", "indexed_chunks", "INTEGER DEFAULT 0"),
    ("projects", "indexed_at", "TIMESTAMP"),
]


def apply_migrations(engine: Engine) -> None:
    """Add any missing columns to tables that already exist."""
    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())

    for table, column, column_type in ADDED_COLUMNS:
        if table not in existing_tables:
            # The table itself is created by create_all.
            continue
        try:
            columns = {c["name"] for c in inspector.get_columns(table)}
        except Exception:
            logger.debug("Could not inspect %s", table, exc_info=True)
            continue

        if column in columns:
            continue

        statement = f"ALTER TABLE {table} ADD COLUMN {column} {column_type}"
        try:
            with engine.begin() as connection:
                connection.execute(text(statement))
            logger.info("Added column %s.%s", table, column)
        except Exception:
            logger.warning(
                "Could not add column %s.%s", table, column, exc_info=True
            )
