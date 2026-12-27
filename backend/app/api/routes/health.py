"""What this server can do right now. It says nothing about paths, keys or learners."""

from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.api.dependencies import get_database
from app.db.database import Database
from app.stt.provider import SpeechState, SpeechToTextProvider, get_stt_provider

router = APIRouter(tags=["system"])


class SpeechStatus(BaseModel):
    provider: str
    state: SpeechState


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    message: str
    offline: bool
    speech: SpeechStatus
    lessons: Literal["ready", "missing"]


@router.get("/health", response_model=HealthResponse, summary="Check backend readiness")
def health_check(
    speech: SpeechToTextProvider = Depends(get_stt_provider),
    database: Database = Depends(get_database),
) -> HealthResponse:
    """Look at what is there. Nothing is loaded, downloaded or contacted by this check."""
    speech_state = speech.state()
    lessons = "ready" if database.has_lessons() else "missing"
    works = speech_state != "unavailable" and lessons == "ready"
    return HealthResponse(
        status="ok" if works else "degraded",
        message="Voice2Learn is running" if works else "Voice2Learn is running, but a part of it is missing",
        offline=True,
        speech=SpeechStatus(provider=speech.name, state=speech_state),
        lessons=lessons,
    )
