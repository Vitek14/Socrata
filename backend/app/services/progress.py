"""How much of the reading has been done.

Everything here comes from what the app already writes: chapters and their
objectives, reading sessions and their dialogue, and the gaps.  Nothing is
counted that is not recorded — a number on a dashboard that is a guess is
worse than no number.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
from typing import Any

from sqlmodel import Session, select

from app.models import (
    Chapter,
    KnowledgeGap,
    Project,
    ReadingSession,
    SocraticMessage,
)

logger = logging.getLogger(__name__)

#: How many days the activity strip shows.
ACTIVITY_DAYS = 14


def _sessions(db: Session, project_id: int | None = None) -> list[ReadingSession]:
    query = select(ReadingSession)
    if project_id is not None:
        query = query.where(ReadingSession.project_id == project_id)
    return list(db.exec(query).all())


def _chapters(db: Session, project_id: int) -> list[Chapter]:
    return list(
        db.exec(select(Chapter).where(Chapter.project_id == project_id)).all()
    )


def _covered_objectives(
    db: Session, chapter: Chapter, sessions: list[ReadingSession]
) -> list[str]:
    """The objectives of a chapter the student has demonstrated.

    Each session stores the indices the model reported as covered; the last
    such record in a session is the one that counts.
    """
    objectives = chapter.learning_objectives or []
    if not objectives:
        return []

    covered: set[int] = set()
    for session in sessions:
        if session.chapter_id != chapter.id:
            continue

        record = db.exec(
            select(SocraticMessage)
            .where(SocraticMessage.session_id == session.id)
            .where(SocraticMessage.kind == "covered")
            .order_by(SocraticMessage.id.desc())
        ).first()
        if record is None:
            continue

        try:
            indices = json.loads(record.content or "[]")
        except ValueError:
            continue
        for index in indices:
            try:
                covered.add(int(index))
            except (TypeError, ValueError):
                continue

    return [
        objective
        for index, objective in enumerate(objectives)
        if index in covered
    ]


def _gaps(db: Session, project_id: int | None = None) -> list[KnowledgeGap]:
    query = select(KnowledgeGap)
    if project_id is not None:
        query = query.where(KnowledgeGap.project_id == project_id)
    return list(db.exec(query).all())


def _exercises(db: Session) -> dict[int, dict[str, int]]:
    """Exercises set and passed, per project.

    A task is one message; its verdict is another, so a project's exercises
    are counted from the task messages and the passes from the verdicts.
    """
    counts: dict[int, dict[str, int]] = {}

    try:
        messages = db.exec(
            select(SocraticMessage).where(
                SocraticMessage.kind.in_(["task", "check"])
            )
        ).all()
    except Exception:
        logger.debug("Could not read the exercises", exc_info=True)
        return counts

    if not messages:
        return counts

    sessions = {s.id: s for s in db.exec(select(ReadingSession)).all()}

    for message in messages:
        session = sessions.get(message.session_id)
        if session is None:
            continue

        entry = counts.setdefault(session.project_id, {"set": 0, "passed": 0})
        if message.kind == "task":
            entry["set"] += 1
            continue

        try:
            payload = json.loads(message.content or "{}")
        except ValueError:
            payload = {}
        if isinstance(payload, dict) and payload.get("verdict") == "pass":
            entry["passed"] += 1

    return counts


def _activity(db: Session) -> list[dict[str, Any]]:
    """Answers per day, for the strip at the top of the page."""
    today = dt.datetime.now(dt.UTC).date()
    start = today - dt.timedelta(days=ACTIVITY_DAYS - 1)

    try:
        since = dt.datetime.combine(start, dt.time.min, tzinfo=dt.UTC)
        messages = db.exec(
            select(SocraticMessage).where(SocraticMessage.created_at >= since)
        ).all()
    except Exception:
        logger.debug("Could not read the activity", exc_info=True)
        messages = []

    counts: dict[str, int] = {}
    for message in messages:
        created = message.created_at
        if created is None:
            continue
        if created.tzinfo is None:
            created = created.replace(tzinfo=dt.UTC)
        key = created.date().isoformat()
        counts[key] = counts.get(key, 0) + 1

    days = []
    for offset in range(ACTIVITY_DAYS):
        day = start + dt.timedelta(days=offset)
        key = day.isoformat()
        days.append({"date": key, "count": counts.get(key, 0)})
    return days


def _streak(days: list[dict[str, Any]]) -> int:
    """Consecutive days with something in them, up to today."""
    streak = 0
    for day in reversed(days):
        if day["count"] > 0:
            streak += 1
        elif streak == 0 and day["date"] == days[-1]["date"]:
            # Today may simply not have started yet.
            continue
        else:
            break
    return streak


def summary(db: Session) -> dict[str, Any]:
    """The whole picture, and one line per project."""
    projects = list(db.exec(select(Project)).all())
    all_sessions = _sessions(db)
    all_gaps = _gaps(db)
    exercises = _exercises(db)
    activity = _activity(db)

    per_project = []
    for project in projects:
        chapters = _chapters(db, project.id or 0)
        sessions = [s for s in all_sessions if s.project_id == project.id]
        completed = [s for s in sessions if s.status == "completed"]

        objectives_total = sum(len(c.learning_objectives or []) for c in chapters)
        covered = 0
        done_chapters = 0
        for chapter in chapters:
            chapter_covered = _covered_objectives(db, chapter, sessions)
            covered += len(chapter_covered)
            if chapter.learning_objectives and len(chapter_covered) >= len(
                chapter.learning_objectives
            ):
                done_chapters += 1

        gaps = [g for g in all_gaps if g.project_id == project.id]
        tasks = exercises.get(project.id, {"set": 0, "passed": 0})
        last_studied = max(
            (s.created_at for s in sessions if s.created_at), default=None
        )

        per_project.append(
            {
                "id": project.id,
                "title": project.title,
                "status": project.status,
                "chapters": len(chapters),
                "chapters_done": done_chapters,
                "sessions": len(sessions),
                "sessions_completed": len(completed),
                "objectives_total": objectives_total,
                "objectives_covered": covered,
                "gaps_open": sum(1 for g in gaps if not g.resolved),
                "gaps_resolved": sum(1 for g in gaps if g.resolved),
                "exercises": tasks["set"],
                "exercises_passed": tasks["passed"],
                "last_studied": last_studied.isoformat() if last_studied else None,
            }
        )

    per_project.sort(key=lambda entry: entry["last_studied"] or "", reverse=True)

    totals = {
        "projects": len(projects),
        "chapters": sum(entry["chapters"] for entry in per_project),
        "chapters_done": sum(entry["chapters_done"] for entry in per_project),
        "sessions": len(all_sessions),
        "sessions_completed": sum(
            1 for s in all_sessions if s.status == "completed"
        ),
        "objectives_total": sum(entry["objectives_total"] for entry in per_project),
        "objectives_covered": sum(
            entry["objectives_covered"] for entry in per_project
        ),
        "gaps_open": sum(1 for g in all_gaps if not g.resolved),
        "gaps_resolved": sum(1 for g in all_gaps if g.resolved),
        "exercises": sum(entry["set"] for entry in exercises.values()),
        "exercises_passed": sum(entry["passed"] for entry in exercises.values()),
        "study_days": sum(1 for day in activity if day["count"] > 0),
        "streak_days": _streak(activity),
    }

    return {"totals": totals, "projects": per_project, "activity": activity}
