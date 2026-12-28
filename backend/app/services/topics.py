"""One bounded model call creates both the syllabus and its reading material."""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlmodel import Session

from app.models import Chapter, LearningPlan, PlanSession, Project
from app.schemas import TopicRequest
from app.services import llm_client

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=180)]


class Lesson(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    title: Title
    objectives: list[Title] = Field(min_length=1, max_length=4)
    reading: str = Field(min_length=50, max_length=4000)


class Course(BaseModel):
    title: Title
    lessons: list[Lesson] = Field(min_length=2, max_length=6)


def create_topic(db: Session, request: TopicRequest) -> Project:
    prompt = f"""Teach the requested topic at {request.level} level, in the language of the request.
Write {request.lessons} short, progressive lessons. Each reading must teach the concept
in 70–110 words with a worked example, not just describe what to study. Give 1–2 testable
objectives per lesson. Do not invent references or links. Return only JSON:
{{"title":"course name","lessons":[{{"title":"lesson name","objectives":["..."],"reading":"Markdown"}}]}}"""
    raw = llm_client.chat_completion_text(
        [{"role": "system", "content": prompt}, {"role": "user", "content": request.topic}],
        temperature=0.3, max_tokens=300 + request.lessons * 400,
    )
    # Validate the entire answer before writing anything. A truncated completion
    # must not leave an empty or half-readable project in the library.
    try:
        course = Course.model_validate(llm_client.extract_json_object(raw))
        if len(course.lessons) != request.lessons:
            raise ValueError("Wrong lesson count")
    except ValueError as exc:
        raise ValueError("The model returned an incomplete course. Try fewer lessons or a more specific topic.") from exc

    project = Project(title=course.title, source_filename="", stored_filename="", status="ready",
                      parsed_content={"parser": "topic", **request.model_dump()})
    db.add(project)
    db.flush()
    plan = LearningPlan(project_id=project.id, model=llm_client.model_name(), chunk_size="small")
    db.add(plan)
    db.flush()
    for index, lesson in enumerate(course.lessons):
        chapter = Chapter(project_id=project.id, index=index, title=lesson.title,
                          start_page=0, end_page=0, text=lesson.reading,
                          learning_objectives=lesson.objectives)
        db.add(chapter)
        db.flush()
        db.add(PlanSession(plan_id=plan.id, project_id=project.id, order=index,
                           title=lesson.title, chapter_indexes=[index], chapter_ids=[chapter.id],
                           estimated_minutes=10, objectives=lesson.objectives, text=lesson.reading))
    db.commit()
    db.refresh(project)
    return project
