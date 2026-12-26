"""Voice transcription and utterance interpretation endpoints."""

import logging
import os
from functools import lru_cache
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile, status
from starlette.concurrency import run_in_threadpool

from app.api.dependencies import get_curriculum_assistant, get_current_student, get_topics
from app.api.schemas import (
    CurriculumSourceMetadata,
    SpeechReadyResponse,
    TranscriptionMetadata,
    TranscriptionResponse,
    VoiceInterpretRequest,
    VoiceInterpretResponse,
)
from app.core.config import get_settings
from app.stt.provider import (
    STTAudioTooLongError,
    STTAuthenticationError,
    STTConfigurationError,
    STTModelError,
    STTProviderError,
    STTRateLimitError,
    STTTimeoutError,
    STTTranscriptionError,
    STTUnavailableError,
    SpeechToTextProvider,
    get_stt_provider,
)
from app.stt.queue import ClientLeftError, SpeechBusyError, SpeechQueue
from app.voice.meaning import Topic, interpret, scene_of
from app.voice.turns import turn_state
from app.voice.understanding import Understanding, get_default_llm_provider, understand

logger = logging.getLogger(__name__)

# Transcription uses this computer's processor, so it is for signed-in learners only.
router = APIRouter(prefix="/voice", tags=["voice"], dependencies=[Depends(get_current_student)])

SUPPORTED_AUDIO_TYPES = {
    "audio/wav": ".wav",
    "audio/x-wav": ".wav",
    "audio/webm": ".webm",
}


AFTER_THE_QUESTION = (
    "I can answer lesson questions after you submit this one. "
    "You can say read the question, or read the options."
)
NOT_SET_UP = "Speech recognition is not set up on this computer. Lessons and quizzes still work without it."


@lru_cache
def get_speech_queue() -> SpeechQueue:
    settings = get_settings()
    return SpeechQueue(settings.stt_concurrency, settings.stt_queue)


@router.post("/prepare", response_model=SpeechReadyResponse)
def prepare_speech(provider: SpeechToTextProvider = Depends(get_stt_provider)) -> SpeechReadyResponse:
    """Load the speech model, so the browser opens the microphone only when it can be understood."""
    try:
        provider.prepare()
    except (STTUnavailableError, STTModelError) as error:
        logger.warning("speech_not_ready error=%s", type(error).__name__)
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=NOT_SET_UP) from error
    return SpeechReadyResponse(provider=provider.name, state=provider.state())


@router.post("/transcribe", response_model=TranscriptionResponse)
async def transcribe_audio(
    request: Request,
    audio: UploadFile = File(...),
    provider: SpeechToTextProvider = Depends(get_stt_provider),
    queue: SpeechQueue = Depends(get_speech_queue),
) -> TranscriptionResponse:
    """Transcribe a small WAV or WebM upload without retaining the audio."""
    content_type = (audio.content_type or "").split(";", maxsplit=1)[0].casefold().strip()
    suffix = SUPPORTED_AUDIO_TYPES.get(content_type)
    if suffix is None:
        await audio.close()
        raise HTTPException(status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, detail="Use WAV or WebM audio")

    settings = get_settings()
    audio_bytes = await audio.read(settings.stt_max_upload_bytes + 1)
    await audio.close()
    if len(audio_bytes) > settings.stt_max_upload_bytes:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="Audio upload is too large")
    if not audio_bytes:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Audio upload is empty")

    temporary_path: Path | None = None
    try:
        async with queue.place(request.is_disconnected):
            with NamedTemporaryFile(suffix=suffix, delete=False) as temporary_file:
                temporary_path = Path(temporary_file.name)
                temporary_file.write(audio_bytes)
            result = await run_in_threadpool(provider.transcribe, temporary_path)
    except SpeechBusyError as error:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Many learners are speaking at the moment. Please try again shortly.",
            headers={"Retry-After": "1"},
        ) from error
    except ClientLeftError as error:
        # Nobody reads this reply. The recording was never opened.
        raise HTTPException(status_code=499, detail="The request was withdrawn") from error
    except STTAudioTooLongError as error:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="The recording is too long"
        ) from error
    except STTConfigurationError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(error),
        ) from error
    except STTAuthenticationError as error:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Speech recognition provider authentication failed.",
        ) from error
    except STTRateLimitError as error:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Speech recognition rate limit reached. Please try again shortly.",
        ) from error
    except STTTimeoutError as error:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Speech recognition request timed out.",
        ) from error
    except STTProviderError as error:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(error),
        ) from error
    except STTUnavailableError as error:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=NOT_SET_UP) from error
    except STTModelError as error:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=NOT_SET_UP) from error
    except STTTranscriptionError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Audio could not be transcribed. Try a short WAV or WebM recording.",
        ) from error
    finally:
        if temporary_path is not None:
            try:
                os.unlink(temporary_path)
            except FileNotFoundError:
                pass

    if not result.text.strip():
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="No speech was detected")

    # Never log what the learner said, only that it worked.
    logger.info("speech_transcribed audio_seconds=%s model=%s", result.duration_seconds, result.model)

    return TranscriptionResponse(
        text=result.text,
        turn=turn_state(result.text),
        metadata=TranscriptionMetadata(
            language=result.language,
            duration_seconds=result.duration_seconds,
            model=result.model,
            device=result.device,
        ),
    )


@router.post("/interpret", response_model=VoiceInterpretResponse)
def interpret_voice(
    payload: VoiceInterpretRequest,
    assistant: Any = Depends(get_curriculum_assistant),
    topics: tuple[Topic, ...] = Depends(get_topics),
) -> VoiceInterpretResponse:
    """Classify with fast rules first and optional structured local reasoning second."""
    context = payload.context
    interpretation = interpret(payload.text, scene_of(context.model_dump(), topics))
    asks_for_a_place = interpretation.intent == "unknown" and interpretation.request
    if interpretation.reply or asks_for_a_place or interpretation.intent not in {"unknown", "question"}:
        understanding = None
    elif interpretation.intent == "question" and context.active_quiz and context.question_open is not False:
        # Reading the quiz question aloud would otherwise be answered from the lesson.
        understanding = Understanding(interpretation, "learning", response=AFTER_THE_QUESTION)
    else:
        understanding = understand(
            # "I was wondering how plants make food" asks "how plants make food".
            (interpretation.request if interpretation.intent == "question" else None) or payload.text,
            context.model_dump(),
            interpretation,
            get_default_llm_provider(get_settings()),
            assistant=assistant,
        )
    if understanding:
        interpretation = understanding.interpretation
        category = understanding.category
        response = understanding.response
        clarification = understanding.clarification
        source_meta = None
        if understanding.source:
            source_meta = CurriculumSourceMetadata(
                subject_id=understanding.source.subject_id,
                subject_name=understanding.source.subject_name,
                chapter_id=understanding.source.chapter_id,
                chapter_title=understanding.source.chapter_title,
                concept_id=understanding.source.concept_id,
                concept_title=understanding.source.concept_title,
            )
    else:
        # The rules may have words for the learner instead of a command.
        category = "clarification" if interpretation.reply else None
        response = interpretation.reply
        clarification = None
        source_meta = None

    # No command name: "SELECT_OPTION_B" is the learner's answer.
    logger.info(
        "speech_interpreted intent=%s has_command=%s confidence=%.2f",
        interpretation.intent, interpretation.command is not None, interpretation.confidence,
    )

    return VoiceInterpretResponse(
        intent=interpretation.intent,
        confidence=interpretation.confidence,
        command=interpretation.command,
        answer=interpretation.answer,
        request=interpretation.request,
        option=interpretation.option,
        category=category,
        response=response,
        clarification=clarification,
        source=source_meta,
    )
