"""Progress: what has been read, what has been covered, what is still open."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlmodel import Session

from app.core.db import get_db
from app.services import progress as progress_service

router = APIRouter(prefix="/api", tags=["progress"])


@router.get("/progress")
def progress(db: Session = Depends(get_db)) -> dict[str, object]:
    """The dashboard's numbers, all of them from what the app recorded."""
    return progress_service.summary(db)
