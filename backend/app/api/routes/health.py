"""What this server can do right now. It says nothing about paths, keys or learners."""

from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.api.dependencies import get_database
from app.core.config import Settings, get_settings
from app.db.database import Database
from app.stt.provider import SpeechState, SpeechToTextProvider, get_stt_provider
from app.voice.understanding import get_default_llm_provider

router = APIRouter(tags=["system"])


class SpeechStatus(BaseModel):
    provider: str
    state: SpeechState


class LanguageModelStatus(BaseModel):
    """Optional. Without one, commands and lesson answers use the built-in rules."""

    provider: Literal["none", "ollama", "groq"]
    # A model is only contacted when a learner asks something, so its state is never guessed.
    state: Literal["not_configured", "unknown"]


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    message: str
    # True when no part of the app may send words or recordings to another company.
    offline: bool
    speech: SpeechStatus
    language_model: LanguageModelStatus
    lessons: Literal["ready", "missing"]


@router.get("/health", response_model=HealthResponse, summary="Check backend readiness")
def health_check(
    settings: Settings = Depends(get_settings),
    speech: SpeechToTextProvider = Depends(get_stt_provider),
    database: Database = Depends(get_database),
) -> HealthResponse:
    """Look at what is there. Nothing is loaded, downloaded or contacted by this check."""
    model = get_default_llm_provider(settings)
    speech_state = speech.state()
    lessons = "ready" if database.has_lessons() else "missing"
    works = speech_state != "unavailable" and lessons == "ready"
    return HealthResponse(
        status="ok" if works else "degraded",
        message="Voice2Learn is running" if works else "Voice2Learn is running, but a part of it is missing",
        offline=not settings.cloud_ai,
        speech=SpeechStatus(provider=speech.name, state=speech_state),
        language_model=LanguageModelStatus(
            provider=model.name, state="unknown" if model.configured else "not_configured"
        ),
        lessons=lessons,
    )
