"""Study metrics from recorded events. Reading progress uses the current plan."""

from __future__ import annotations

import datetime as dt
import json
from collections import Counter, defaultdict
from typing import Any

from sqlalchemy import func
from sqlmodel import Session, select

from app.models import (Chapter, KnowledgeGap, LearningPlan, PlanSession, Project,
                        ReadingSession, SocraticMessage)
from app.services.socratic import covered_indices

ACTIVITY_DAYS = 14
METRICS = ("chapters", "chapters_done", "sessions", "sessions_completed", "objectives_total",
           "objectives_covered", "gaps_open", "gaps_resolved", "exercises", "exercises_passed")


def _utc(stamp: dt.datetime) -> dt.datetime:
    # SQLite drops the UTC offset on round-trip.
    return stamp.astimezone(dt.UTC) if stamp.tzinfo else stamp.replace(tzinfo=dt.UTC)


def summary(db: Session) -> dict[str, Any]:
    # Select only the columns we need. Even a small library can contain hundreds
    # of MB of page text, plan snapshots and retrieved passages.
    projects = {
        pid: dict.fromkeys(METRICS, 0) | dict(id=pid, title=title, status=status, last_studied=None)
        for pid, title, status in db.exec(select(Project.id, Project.title, Project.status))
    }
    chapter_goals = {}
    for cid, pid, goals in db.exec(select(Chapter.id, Chapter.project_id, Chapter.learning_objectives)):
        projects[pid]["chapters"] += 1
        chapter_goals[cid] = goals or []
    latest = select(func.max(LearningPlan.id)).group_by(LearningPlan.project_id)
    goal_counts = {}
    plan_chapters = {}
    for item, pid, ids, goals in db.exec(select(
        PlanSession.id, PlanSession.project_id, PlanSession.chapter_ids, PlanSession.objectives
    ).where(PlanSession.plan_id.in_(latest))):
        plan_chapters[item] = ids or []
        goal_counts[item] = len(goals or (chapter_goals.get(ids[0], []) if ids else []))
        projects[pid]["objectives_total"] += goal_counts[item]

    completed = defaultdict(set)
    sessions = {}
    for sid, pid, item, status, created, finished in db.exec(select(
        ReadingSession.id, ReadingSession.project_id, ReadingSession.plan_session_id,
        ReadingSession.status, ReadingSession.created_at, ReadingSession.completed_at,
    )):
        sessions[sid] = (pid, item)
        row = projects[pid]
        row["sessions"] += 1
        if status == "completed":
            row["sessions_completed"] += 1
            completed[pid].update(plan_chapters.get(item, []))
        row["last_studied"] = max(row["last_studied"] or "", _utc(finished or created).isoformat())
    for pid, ids in completed.items():
        projects[pid]["chapters_done"] = len(ids.intersection(chapter_goals))

    for pid, resolved, count in db.exec(select(
        KnowledgeGap.project_id, KnowledgeGap.resolved, func.count()
    ).group_by(KnowledgeGap.project_id, KnowledgeGap.resolved)):
        projects[pid]["gaps_resolved" if resolved else "gaps_open"] = count

    covered = defaultdict(set)
    pending = set()
    for sid, kind, content in db.exec(select(
        SocraticMessage.session_id, SocraticMessage.kind, SocraticMessage.content
    ).where(SocraticMessage.kind.in_(["task", "check", "covered"])).order_by(SocraticMessage.id)):
        if sid not in sessions:
            continue
        pid, item = sessions[sid]
        if kind == "covered" and item in goal_counts:
            covered[item].update(covered_indices(content, goal_counts[item]))
        elif kind == "task":
            projects[pid]["exercises"] += 1
            pending.add(sid)
        elif kind == "check" and sid in pending:
            try:
                check = json.loads(content)
            except ValueError:
                continue
            if isinstance(check, dict) and check.get("verdict") in ("pass", "partial", "fail"):
                pending.remove(sid)
                projects[pid]["exercises_passed"] += int(check["verdict"] == "pass")
    for pid, item in set(sessions.values()):
        projects[pid]["objectives_covered"] += len(covered[item])

    answers = Counter()
    for sid, created in db.exec(select(SocraticMessage.session_id, SocraticMessage.created_at).where(
        SocraticMessage.role == "user", SocraticMessage.kind == "answer"
    )):
        if sid in sessions:
            stamp = _utc(created)
            answers[stamp.date()] += 1
            row = projects[sessions[sid][0]]
            row["last_studied"] = max(row["last_studied"], stamp.isoformat())

    today = dt.datetime.now(dt.UTC).date()
    day = dt.timedelta(days=1)
    dates = [today - i * day for i in reversed(range(ACTIVITY_DAYS))]
    activity = [{"date": d.isoformat(), "count": answers[d]} for d in dates]
    cursor = today if answers[today] else today - day
    streak = 0
    while answers[cursor]:
        streak += 1
        cursor -= day

    rows = sorted(projects.values(), key=lambda p: p["last_studied"] or "", reverse=True)
    totals = {metric: sum(p[metric] for p in rows) for metric in METRICS}
    totals.update(projects=len(rows), study_days=sum(bool(answers[d]) for d in dates), streak_days=streak)
    return {"totals": totals, "projects": rows, "activity": activity}
