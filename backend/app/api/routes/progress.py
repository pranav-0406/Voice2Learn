from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.dependencies import get_current_student, get_database, require_own_record
from app.api.schemas import (
    LearnerPositionResponse,
    LearnerPositionSaveRequest,
    ProgressResponse,
)
from app.db.database import Database

router = APIRouter(tags=["progress"])


@router.get("/progress/{learner_id}", response_model=ProgressResponse)
def get_progress(
    learner_id: UUID,
    student: dict = Depends(get_current_student),
    database: Database = Depends(get_database),
) -> ProgressResponse:
    """Return persisted points, ability, streaks, and topic and lesson progress."""
    progress = database.get_progress(require_own_record(learner_id, student))
    if progress is None:
        raise HTTPException(status_code=404, detail="Learner not found")
    return ProgressResponse.model_validate(progress)


@router.post("/progress/position", response_model=LearnerPositionResponse)
def save_active_position(
    payload: LearnerPositionSaveRequest,
    student: dict = Depends(get_current_student),
    database: Database = Depends(get_database),
) -> LearnerPositionResponse:
    """Save the learner's last visited curriculum concept/chapter position."""
    learner_id = require_own_record(payload.learner_id, student)
    if payload.lesson_id:
        chapter = database.chapter_of_lesson(payload.lesson_id)
        if not chapter:
            raise HTTPException(status_code=404, detail="Lesson not found")
        database.save_lesson_position(learner_id, str(chapter["subject_id"]), payload.lesson_id)
        return LearnerPositionResponse(**(database.get_active_position(learner_id, str(chapter["subject_id"])) or {}))
    saved = database.save_active_position(
        learner_id=learner_id,
        subject_id=payload.subject_id,
        chapter_id=payload.chapter_id,
        concept_id=payload.concept_id,
    )
    pos = database.get_active_position(learner_id, payload.subject_id)
    if not pos:
        return LearnerPositionResponse(**saved)
    return LearnerPositionResponse(**pos)


@router.get("/progress/{learner_id}/position", response_model=LearnerPositionResponse | None)
def get_active_position(
    learner_id: str,
    subject_id: str | None = Query(default=None),
    student: dict = Depends(get_current_student),
    database: Database = Depends(get_database),
) -> LearnerPositionResponse | None:
    """Get the learner's last visited concept/chapter position."""
    pos = database.get_active_position(require_own_record(learner_id, student), subject_id)
    if not pos:
        return None
    return LearnerPositionResponse(**pos)
