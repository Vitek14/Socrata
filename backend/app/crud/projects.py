"""CRUD helpers for projects and their children."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import defer
from sqlmodel import Session, select

from app.models import (
    Chapter,
    ImageAsset,
    KnowledgeGap,
    LearningPlan,
    PlanSession,
    Project,
    ReadingSession,
    SocraticMessage,
)


def get_project(session: Session, project_id: int) -> Project | None:
    return session.get(Project, project_id)


def list_projects(session: Session) -> list[Project]:
    return list(session.exec(select(Project).options(defer(Project.parsed_content), defer(Project.outline))
                             .order_by(Project.created_at.desc())))


def create_project(
    session: Session,
    *,
    title: str,
    source_filename: str,
    stored_filename: str,
) -> Project:
    project = Project(
        title=title,
        source_filename=source_filename,
        stored_filename=stored_filename,
        status="parsing",
    )
    session.add(project)
    # The upload route commits only after the PDF is safely on disk.
    session.flush()
    return project


def list_chapters(session: Session, project_id: int) -> list[Chapter]:
    return list(
        session.exec(
            select(Chapter)
            .where(Chapter.project_id == project_id)
            .order_by(Chapter.index)
        )
    )


def list_images(session: Session, project_id: int) -> list[ImageAsset]:
    return list(
        session.exec(
            select(ImageAsset).where(ImageAsset.project_id == project_id).order_by(ImageAsset.id)
        )
    )


def replace_chapters(
    session: Session, project_id: int, chapters: list[dict[str, Any]]
) -> list[Chapter]:
    for existing in list_chapters(session, project_id):
        session.delete(existing)
    session.commit()

    created: list[Chapter] = []
    for index, data in enumerate(chapters):
        chapter = Chapter(
            project_id=project_id,
            index=index,
            title=data["title"],
            start_page=data["start_page"],
            end_page=data["end_page"],
            text=data.get("text", ""),
            headings=data.get("headings", []),
            learning_objectives=data.get("learning_objectives", []),
        )
        session.add(chapter)
        created.append(chapter)
    session.commit()
    for chapter in created:
        session.refresh(chapter)
    return created


def get_latest_plan(session: Session, project_id: int) -> LearningPlan | None:
    return session.exec(
        select(LearningPlan)
        .where(LearningPlan.project_id == project_id)
        .order_by(LearningPlan.id.desc())
    ).first()


def list_plan_sessions(session: Session, plan_id: int) -> list[PlanSession]:
    return list(
        session.exec(
            select(PlanSession).where(PlanSession.plan_id == plan_id).order_by(PlanSession.order)
        )
    )


def list_reading_sessions(session: Session, project_id: int) -> list[ReadingSession]:
    return list(
        session.exec(
            select(ReadingSession)
            .where(ReadingSession.project_id == project_id)
            .order_by(ReadingSession.created_at.desc())
        )
    )


def list_messages(session: Session, session_id: int) -> list[SocraticMessage]:
    return list(
        session.exec(
            select(SocraticMessage)
            .where(SocraticMessage.session_id == session_id)
            .order_by(SocraticMessage.id)
        )
    )


def list_gaps(session: Session, project_id: int) -> list[KnowledgeGap]:
    return list(
        session.exec(
            select(KnowledgeGap)
            .where(KnowledgeGap.project_id == project_id)
            .order_by(KnowledgeGap.created_at)
        )
    )
