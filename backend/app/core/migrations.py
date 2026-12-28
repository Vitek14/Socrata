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
    ("app_settings", "model_override", "BOOLEAN DEFAULT FALSE"),
    ("app_settings", "extractor", "VARCHAR"),
    ("app_settings", "extractor_model_path", "VARCHAR"),
    ("app_settings", "mineru_model_path", "VARCHAR DEFAULT ''"),
    ("app_settings", "extractor_device", "VARCHAR"),
    ("app_settings", "mineru_tier", "VARCHAR"),
    ("app_settings", "mineru_local", "BOOLEAN DEFAULT TRUE"),
    ("app_settings", "projects_dir", "VARCHAR"),
    ("app_settings", "documents_dir", "VARCHAR"),
    ("app_settings", "socratic_language", "VARCHAR"),
    ("app_settings", "context_chars", "INTEGER"),
    ("app_settings", "formula_enrichment", "BOOLEAN DEFAULT FALSE"),
]

# Values for rows that existed before a column was added.
BACKFILL: list[tuple[str, str, str]] = [
    ("app_settings", "extractor", "'docling'"),
    ("app_settings", "extractor_model_path", "''"),
    ("app_settings", "extractor_device", "'auto'"),
    ("app_settings", "mineru_tier", "'flash'"),
    ("app_settings", "projects_dir", "''"),
    ("app_settings", "documents_dir", "''"),
    ("app_settings", "socratic_language", "'auto'"),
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
                # Older versions shared one folder. Preserve it for whichever
                # extractor the user had selected, once, on upgrade.
                if column == "mineru_model_path":
                    connection.execute(text(
                        "UPDATE app_settings SET mineru_model_path = COALESCE(extractor_model_path, ''), "
                        "extractor_model_path = '' WHERE extractor = 'mineru'"
                    ))
            logger.info("Added column %s.%s", table, column)
        except Exception:
            logger.warning(
                "Could not add column %s.%s", table, column, exc_info=True
            )

    _backfill(engine)


def _backfill(engine: Engine) -> None:
    """Give rows that predate a column a sensible value."""
    for table, column, value in BACKFILL:
        try:
            with engine.begin() as connection:
                connection.execute(
                    text(
                        f"UPDATE {table} SET {column} = {value} "
                        f"WHERE {column} IS NULL"
                    )
                )
        except Exception:
            logger.debug(
                "Could not backfill %s.%s", table, column, exc_info=True
            )
