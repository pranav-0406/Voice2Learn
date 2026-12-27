"""Local speech recognition with Faster-Whisper."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from importlib.util import find_spec
import logging
import os
from pathlib import Path
from threading import Lock
from typing import Literal, Protocol

from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)


class STTUnavailableError(Exception):
    """Raised when optional speech recognition cannot be used."""


class STTModelError(Exception):
    """Raised when the configured local model cannot be loaded or used."""


class STTTranscriptionError(Exception):
    """Raised when an uploaded audio stream cannot be decoded or transcribed."""


class STTAudioTooLongError(Exception):
    """Raised when a recording lasts longer than one spoken request can."""


@dataclass(frozen=True)
class TranscriptionResult:
    text: str
    language: str | None
    duration_seconds: float | None
    model: str
    device: str


# loaded: ready to use. available: its files are on this computer, and nothing is loaded yet.
# unavailable: something is missing or broken. unknown: nobody has checked.
SpeechState = Literal["loaded", "available", "unavailable", "unknown"]


class SpeechToTextProvider(Protocol):
    name: str

    def state(self) -> SpeechState: ...
    def prepare(self) -> None: ...
    def transcribe(self, audio_path: Path) -> TranscriptionResult: ...


MODEL_FILES = ("config.json", "model.bin", "tokenizer.json")
_PLAIN_SIZES = {"tiny", "base", "small", "medium", "tiny.en", "base.en", "small.en", "medium.en"}


class FasterWhisperProvider:
    """Recognises speech with a Whisper model that is already on this computer.

    The model is loaded when voice is first used. It is never downloaded from here: a missing
    model is reported, and docs/OFFLINE_READINESS.md has the command that fetches it.
    """

    name = "local"

    def __init__(self, settings: Settings) -> None:
        self._model_size = settings.stt_model_size
        self._device = settings.stt_device
        self._compute_type = settings.stt_compute_type
        self._beam_size = settings.stt_beam_size
        self._vad_filter = settings.stt_vad_filter
        self._cpu_threads = settings.stt_cpu_threads
        self._prompt = settings.stt_prompt
        self._longest = settings.stt_max_seconds
        self._model: object | None = None
        self._failed = False
        self._loading = Lock()

    def state(self) -> SpeechState:
        """What is known without loading anything. It takes milliseconds."""
        if self._model is not None:
            return "loaded"
        if self._failed or find_spec("faster_whisper") is None:
            return "unavailable"
        if os.path.isdir(self._model_size):
            found = all((Path(self._model_size) / name).is_file() for name in MODEL_FILES)
            return "available" if found else "unavailable"
        if self._model_size not in _PLAIN_SIZES:
            return "unknown"
        from huggingface_hub import try_to_load_from_cache

        files = (try_to_load_from_cache(f"Systran/faster-whisper-{self._model_size}", name) for name in MODEL_FILES)
        return "available" if all(isinstance(file, str) for file in files) else "unavailable"

    def prepare(self) -> None:
        """Loads the model, so that the first request does not have to wait for it."""
        self._get_model()

    def _model_folder(self, download_model) -> str:
        if os.path.isdir(self._model_size):
            folder = Path(self._model_size)
        else:
            folder = Path(download_model(self._model_size, local_files_only=True))
        missing = [name for name in MODEL_FILES if not (folder / name).is_file()]
        if missing:
            # Without its tokenizer file, faster-whisper would fetch one from the internet.
            raise FileNotFoundError(f"The speech model is incomplete: {', '.join(missing)}")
        return str(folder)

    def _get_model(self):
        # Two first requests at once must not load the model twice.
        with self._loading:
            if self._model is None:
                try:
                    self._model = self._load()
                    self._failed = False
                except Exception:
                    self._failed = True
                    raise
            return self._model

    def _load(self):
        # Read by the Hugging Face library when it is first imported.
        os.environ.setdefault("HF_HUB_OFFLINE", "1")
        try:
            from faster_whisper import WhisperModel, download_model
        except ImportError as error:
            logger.warning(
                "stt_dependency_unavailable model=%s device=%s compute_type=%s",
                self._model_size,
                self._device,
                self._compute_type,
                exc_info=True,
            )
            raise STTUnavailableError("Optional faster-whisper dependency is not installed") from error
        try:
            model_options = {
                "device": self._device,
                "compute_type": self._compute_type,
            }
            if self._cpu_threads:
                model_options["cpu_threads"] = self._cpu_threads
            return WhisperModel(self._model_folder(download_model), **model_options)
        except Exception as error:
            logger.exception(
                "stt_model_initialization_failed model=%s device=%s compute_type=%s",
                self._model_size,
                self._device,
                self._compute_type,
            )
            raise STTModelError("The configured speech model could not be initialized") from error

    def transcribe(self, audio_path: Path) -> TranscriptionResult:
        model = self._get_model()
        try:
            segments, info = model.transcribe(
                str(audio_path),
                language="en",
                beam_size=self._beam_size,
                vad_filter=self._vad_filter,
                condition_on_previous_text=False,
                initial_prompt=self._prompt,
            )
            # The words are recognised while `segments` is read, so nothing slow has happened yet.
            if (getattr(info, "duration", None) or 0) > self._longest:
                raise STTAudioTooLongError("The recording is too long")
            text = " ".join(segment.text.strip() for segment in segments if segment.text.strip())
        except STTAudioTooLongError:
            raise
        except Exception as error:
            logger.exception(
                "stt_transcription_failed model=%s device=%s compute_type=%s",
                self._model_size,
                self._device,
                self._compute_type,
            )
            raise STTTranscriptionError("Audio could not be transcribed by the configured speech model") from error
        return TranscriptionResult(
            text=text,
            language=getattr(info, "language", None),
            duration_seconds=getattr(info, "duration", None),
            model=self._model_size,
            device=self._device,
        )


@lru_cache
def get_stt_provider() -> SpeechToTextProvider:
    return FasterWhisperProvider(get_settings())
