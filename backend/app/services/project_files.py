"""Where a project's files live on disk.

A project folder holds the original PDF, the extracted text and the images:

    projects/
      documents/
        <original>.pdf
      <project-id>/
        document.pdf     the original, for "view original"
        text/            the extracted markdown
        media/           the extracted images
"""

from __future__ import annotations

import logging
import shutil
from pathlib import Path

from app.core.config import settings
from app.services import settings as settings_service

logger = logging.getLogger(__name__)


def project_dir(project_id: int) -> Path:
    """The folder holding one project's files."""
    root = settings_service.projects_root(settings.storage_dir)
    path = root / str(project_id)
    path.mkdir(parents=True, exist_ok=True)
    return path


def project_text_dir(project_id: int) -> Path:
    path = project_dir(project_id) / "text"
    path.mkdir(parents=True, exist_ok=True)
    return path


def project_media_dir(project_id: int) -> Path:
    path = project_dir(project_id) / "media"
    path.mkdir(parents=True, exist_ok=True)
    return path


def documents_dir() -> Path:
    """Where the original PDFs are collected."""
    path = settings_service.documents_root(settings.storage_dir)
    path.mkdir(parents=True, exist_ok=True)
    return path


def store_original(project_id: int, source: Path, filename: str) -> Path:
    """Copy the uploaded PDF into the project's folder."""
    target = project_dir(project_id) / "document.pdf"
    try:
        shutil.copy2(source, target)
    except Exception:
        logger.warning("Could not copy the original document", exc_info=True)
        return source
    return target


def store_extracted_text(project_id: int, text: str) -> Path:
    """Write the extracted markdown next to the project."""
    target = project_text_dir(project_id) / "document.md"
    target.write_text(text, encoding="utf-8")
    return target
