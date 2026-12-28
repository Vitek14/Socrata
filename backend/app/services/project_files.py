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

import filecmp
import logging
from contextlib import suppress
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
    try:
        target = project_dir(project_id) / "document.pdf"
        shutil.copy2(source, target)
    except Exception:
        logger.warning("Could not copy the original document", exc_info=True)
        return source
    return target


def remove_copies(project_id: int, upload: Path, images: list[str]) -> None:
    folder = settings_service.projects_root(settings.storage_dir) / str(project_id)
    original = folder / "document.pdf"
    if not upload.is_file() or not original.is_file() or not filecmp.cmp(upload, original, shallow=False):
        return
    original.unlink()
    (folder / "text" / "document.md").unlink(missing_ok=True)
    for name in images:
        (folder / "media" / name).unlink(missing_ok=True)
    # Leave additional files placed here by the user untouched.
    for path in (folder / "media", folder / "text", folder):
        with suppress(OSError):
            path.rmdir()


def store_extracted_text(project_id: int, text: str) -> Path:
    """Write the extracted markdown next to the project."""
    target = project_text_dir(project_id) / "document.md"
    target.write_text(text, encoding="utf-8")
    return target
