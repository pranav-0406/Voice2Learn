"""Environment-backed settings for the Voice2Learn backend."""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

# pyrefly: ignore[missing-import]
from dotenv import load_dotenv
# Load .env file automatically
load_dotenv(Path(__file__).resolve().parents[2] / ".env")

DEFAULT_CORS_ORIGINS = (
    "http://localhost:5173",
    "http://127.0.0.1:5173",
)

DEFAULT_STT_PROMPT = (
    "Tamil Nadu, Samacheer Kalvi, Chennai, Madurai, Thanjavur, Kaveri, Chola, Pandya, "
    "Pallava, Sangam, Indus Valley, Harappa, states of matter, solid, liquid, gas, "
    "photosynthesis, evaporation, condensation, sublimation, measurement, gravitation, "
    "geometry, fraction, integer, ratio, proportion, option A, option B, option C, option D, "
    "hint, submit, next, repeat, lesson, quiz, progress"
)

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


@dataclass(frozen=True)
class Settings:
    cors_origins: tuple[str, ...] = DEFAULT_CORS_ORIGINS
    database_path: Path = Path("data/voice2learn.sqlite3")
    stt_model_size: str = "small"
    stt_device: str = "cpu"
    stt_compute_type: str = "int8"
    stt_beam_size: int = 1
    stt_vad_filter: bool = True
    stt_cpu_threads: int = 0
    stt_max_upload_bytes: int = 4 * 1024 * 1024
    stt_max_seconds: int = 60
    # Recordings recognised at the same time, and how many more may wait. The rest are told to
    # try again, so one busy moment cannot use all of the server's memory and threads.
    stt_concurrency: int = 1
    stt_queue: int = 4
    stt_prompt: str = DEFAULT_STT_PROMPT
    # The built pages, served from the same address as the API. Missing during development.
    web_folder: Path | None = None
    api_docs: bool = True
    # Signs session tokens. When unset, security.py uses a key generated on this computer.
    secret_key: str | None = None
    # INFO adds one line per voice request with timings and outcomes, never words.
    log_level: str = "WARNING"

def _cors_origins_from_environment() -> tuple[str, ...]:
    """Read comma-separated CORS origins, retaining safe local defaults."""
    raw_origins = os.getenv("VOICE2LEARN_CORS_ORIGINS")
    if not raw_origins:
        return DEFAULT_CORS_ORIGINS

    origins = tuple(origin.strip().rstrip("/") for origin in raw_origins.split(",") if origin.strip())
    return origins or DEFAULT_CORS_ORIGINS


def _database_path_from_environment() -> Path:
    """Return the configured SQLite path or the backend-local development path."""
    configured_path = os.getenv("VOICE2LEARN_DATABASE_PATH")
    if configured_path:
        return Path(configured_path).expanduser()
    return Path(__file__).resolve().parents[2] / "data" / "voice2learn.sqlite3"


def _web_folder_from_environment() -> Path:
    configured_path = os.getenv("VOICE2LEARN_WEB_FOLDER")
    if configured_path:
        return Path(configured_path).expanduser()
    return Path(__file__).resolve().parents[3] / "frontend" / "dist"


def _log_level_from_environment() -> str:
    raw = (os.getenv("VOICE2LEARN_LOG_LEVEL") or "").strip().upper()
    return raw if raw in {"DEBUG", "INFO", "WARNING", "ERROR"} else "WARNING"

def _secret_key_from_environment() -> str | None:
    """Ignore the key that earlier versions published in this file: anyone can sign with it."""
    raw = (os.getenv("VOICE2LEARN_SECRET_KEY") or "").strip()
    return None if raw in {"", "voice2learn-development-secret-key-class6"} else raw


def _stt_prompt_from_environment() -> str:
    raw = os.getenv("VOICE2LEARN_STT_PROMPT")
    if raw is not None and raw.strip():
        return raw.strip()
    return DEFAULT_STT_PROMPT


def _positive_integer_from_environment(name: str, default: int) -> int:
    try:
        value = int(os.getenv(name, str(default)))
    except ValueError:
        return default
    return value if value > 0 else default


def _boolean_from_environment(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.casefold() in {"1", "true", "yes", "on"}


@lru_cache
def get_settings() -> Settings:
    return Settings(
        cors_origins=_cors_origins_from_environment(),
        database_path=_database_path_from_environment(),
        stt_model_size=os.getenv("VOICE2LEARN_STT_MODEL", "small"),
        stt_device=os.getenv("VOICE2LEARN_STT_DEVICE", "cpu"),
        stt_compute_type=os.getenv("VOICE2LEARN_STT_COMPUTE_TYPE", "int8"),
        stt_beam_size=_positive_integer_from_environment("VOICE2LEARN_STT_BEAM_SIZE", 1),
        stt_vad_filter=_boolean_from_environment("VOICE2LEARN_STT_VAD_FILTER", True),
        stt_cpu_threads=_positive_integer_from_environment("VOICE2LEARN_STT_CPU_THREADS", 0),
        stt_max_upload_bytes=_positive_integer_from_environment(
            "VOICE2LEARN_STT_MAX_UPLOAD_BYTES", Settings.stt_max_upload_bytes
        ),
        stt_max_seconds=_positive_integer_from_environment("VOICE2LEARN_STT_MAX_SECONDS", Settings.stt_max_seconds),
        stt_concurrency=_positive_integer_from_environment("VOICE2LEARN_STT_CONCURRENCY", Settings.stt_concurrency),
        stt_queue=_positive_integer_from_environment("VOICE2LEARN_STT_QUEUE", Settings.stt_queue),
        stt_prompt=_stt_prompt_from_environment(),
        web_folder=_web_folder_from_environment(),
        api_docs=_boolean_from_environment("VOICE2LEARN_API_DOCS", True),
        secret_key=_secret_key_from_environment(),
        log_level=_log_level_from_environment(),
    )


