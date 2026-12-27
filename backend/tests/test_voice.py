from pathlib import Path
import logging
import sys
import types

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.main import app
from app.voice.interpreter import interpret_text
from app.stt.provider import (
    FasterWhisperProvider,
    STTModelError,
    STTTranscriptionError,
    STTUnavailableError,
    TranscriptionResult,
    get_stt_provider,
)
from app.voice.interpreter import Interpretation
from app.voice.understanding import understand

pytestmark = pytest.mark.usefixtures("signed_in")


class SuccessfulProvider:
    def __init__(self) -> None:
        self.received_path: Path | None = None

    def transcribe(self, audio_path: Path) -> TranscriptionResult:
        self.received_path = audio_path
        return TranscriptionResult(
            text="Water can be a liquid.",
            language="en",
            duration_seconds=1.25,
            model="small",
            device="cpu",
        )


class UnavailableProvider:
    def transcribe(self, audio_path: Path) -> TranscriptionResult:
        raise STTUnavailableError("not installed")


class BrokenModelProvider:
    def transcribe(self, audio_path: Path) -> TranscriptionResult:
        raise STTModelError("model error")


class BrokenAudioProvider:
    def transcribe(self, audio_path: Path) -> TranscriptionResult:
        raise STTTranscriptionError("audio decode error")


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("VOICE2LEARN_DATABASE_PATH", str(tmp_path / "voice-test.sqlite3"))
    get_settings.cache_clear()
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    get_settings.cache_clear()


def test_interpret_recognises_a_clear_command(client) -> None:
    response = client.post("/api/voice/interpret", json={"text": "next question"})

    assert response.status_code == 200
    assert response.json()["intent"] == "command"
    assert response.json()["confidence"] == 1.0
    assert response.json()["command"] == "NEXT_QUESTION"
    assert response.json()["answer"] is None


def test_interpret_help_is_a_command_with_case_and_punctuation(client) -> None:
    response = client.post("/api/voice/interpret", json={"text": "HELP!"})

    assert response.status_code == 200
    assert response.json()["command"] == "HELP"
    assert response.json()["intent"] == "command"


@pytest.mark.parametrize(
    ("spoken", "command"),
    [
        ("open dashboard", "OPEN_DASHBOARD"),
        ("open science", "OPEN_LESSON"),
        ("start quiz", "OPEN_QUIZ"),
        ("show my progress", "SHOW_PROGRESS"),
        ("select option c", "SELECT_OPTION_C"),
        ("stop speaking", "STOP_SPEAKING"),
    ],
)
def test_interpret_maps_global_accessibility_commands(client, spoken: str, command: str) -> None:
    response = client.post("/api/voice/interpret", json={"text": spoken})

    assert response.status_code == 200
    assert response.json()["intent"] == "command"
    assert response.json()["command"] == command


@pytest.mark.parametrize(
    ("spoken", "command"),
    [
        ("could you open the quiz please", "OPEN_QUIZ"),
        ("take me to the dashboard", "OPEN_DASHBOARD"),
        ("please stop talking", "STOP_SPEAKING"),
        ("pick option b", "SELECT_OPTION_B"),
        ("open quizz", "OPEN_QUIZ"),
        ("what can I say", "HELP"),
    ],
)
def test_interpret_understands_safe_command_paraphrases(client, spoken: str, command: str) -> None:
    response = client.post("/api/voice/interpret", json={"text": spoken})

    assert response.status_code == 200
    assert response.json()["intent"] == "command"
    assert response.json()["command"] == command


@pytest.mark.parametrize("spoken", ["What is photosynthesis?", "why is the sky blue?", "how does matter change?"])
def test_interpret_keeps_educational_questions_out_of_command_matching(client, spoken: str) -> None:
    response = client.post("/api/voice/interpret", json={"text": spoken})

    assert response.status_code == 200
    assert response.json()["intent"] == "question"
    assert response.json()["command"] is None


def test_interpreter_returns_unsupported_for_unknown_intent() -> None:
    fallback = Interpretation(intent="unknown", confidence=0.2)
    result = understand("random words here", {"screen": "/quiz"}, fallback)

    assert result.category == "unsupported"
    assert result.interpretation.command is None


def test_interpreter_returns_learning_for_question_intent() -> None:
    fallback = Interpretation(intent="question", confidence=0.9)
    result = understand("What is photosynthesis?", {"screen": "/concept/1"}, fallback)

    assert result.category == "learning"
    assert result.interpretation.command is None


def test_interpret_uses_quiz_answer_only_in_active_quiz_context(client) -> None:
    active = client.post(
        "/api/voice/interpret", json={"text": "solid", "context": {"active_quiz": True}}
    )
    inactive = client.post("/api/voice/interpret", json={"text": "solid"})

    assert active.json()["intent"] == "quiz_answer"
    assert active.json()["answer"] == "solid"
    assert inactive.json()["intent"] == "unknown"


def test_interpret_recognises_questions_and_ambiguous_input(client) -> None:
    question = client.post("/api/voice/interpret", json={"text": "What is matter?"})
    ambiguous = client.post("/api/voice/interpret", json={"text": "maybe"})
    invalid = client.post("/api/voice/interpret", json={})

    assert question.json()["intent"] == "question"
    assert ambiguous.json()["intent"] == "unknown"
    assert invalid.status_code == 422


def test_transcription_returns_mocked_text_and_removes_temporary_audio(client) -> None:
    provider = SuccessfulProvider()
    app.dependency_overrides[get_stt_provider] = lambda: provider

    response = client.post(
        "/api/voice/transcribe",
        files={"audio": ("sample.wav", b"RIFF test audio", "audio/wav")},
    )

    assert response.status_code == 200
    assert response.json()["text"] == "Water can be a liquid."
    assert response.json()["metadata"] == {
        "language": "en",
        "duration_seconds": 1.25,
        "model": "small",
        "device": "cpu",
    }
    assert provider.received_path is not None
    assert not provider.received_path.exists()


def test_transcription_rejects_invalid_uploads_without_loading_provider(client) -> None:
    unsupported = client.post(
        "/api/voice/transcribe",
        files={"audio": ("notes.txt", b"not audio", "text/plain")},
    )
    empty = client.post(
        "/api/voice/transcribe",
        files={"audio": ("empty.webm", b"", "audio/webm")},
    )

    assert unsupported.status_code == 415
    assert empty.status_code == 422


def test_transcription_enforces_configured_upload_limit(client, monkeypatch) -> None:
    monkeypatch.setenv("VOICE2LEARN_STT_MAX_UPLOAD_BYTES", "4")
    get_settings.cache_clear()

    response = client.post(
        "/api/voice/transcribe",
        files={"audio": ("sample.webm", b"12345", "audio/webm; codecs=opus")},
    )

    assert response.status_code == 413


@pytest.mark.parametrize("provider", [UnavailableProvider(), BrokenModelProvider()])
def test_transcription_handles_unavailable_or_broken_stt_provider(client, provider) -> None:
    app.dependency_overrides[get_stt_provider] = lambda: provider

    response = client.post(
        "/api/voice/transcribe",
        files={"audio": ("sample.wav", b"RIFF test audio", "audio/wav")},
    )

    assert response.status_code == 503
    assert response.json() == {
        "detail": "Speech recognition is not set up on this computer. Lessons and quizzes still work without it."
    }


def test_transcription_reports_unreadable_audio_without_claiming_stt_is_unavailable(client) -> None:
    app.dependency_overrides[get_stt_provider] = lambda: BrokenAudioProvider()

    response = client.post(
        "/api/voice/transcribe",
        files={"audio": ("sample.wav", b"RIFF invalid audio", "audio/wav")},
    )

    assert response.status_code == 422
    assert response.json() == {"detail": "Audio could not be transcribed. Try a short WAV or WebM recording."}


def test_provider_logs_dependency_and_model_initialization_failure_categories(monkeypatch, caplog) -> None:
    caplog.set_level(logging.WARNING, logger="app.stt.provider")
    monkeypatch.setitem(sys.modules, "faster_whisper", None)

    with pytest.raises(STTUnavailableError):
        FasterWhisperProvider(Settings())._get_model()

    assert "stt_dependency_unavailable" in caplog.text

    fake_module = types.ModuleType("faster_whisper")

    class FailingWhisperModel:
        def __init__(self, *args, **kwargs) -> None:
            raise RuntimeError("simulated model initialization failure")

    fake_module.WhisperModel = FailingWhisperModel
    fake_module.download_model = lambda size, local_files_only: "no-such-folder"
    monkeypatch.setitem(sys.modules, "faster_whisper", fake_module)

    with pytest.raises(STTModelError):
        FasterWhisperProvider(Settings())._get_model()

    assert "stt_model_initialization_failed" in caplog.text


@pytest.mark.parametrize(
    ("spoken", "expected_command"),
    [
        ("need a hint", "HINT"),
        ("give me a clue", "HINT"),
        ("help me with this question", "HINT"),
        ("can you give me a hint please", "HINT"),
        ("next concept", "NEXT_CONCEPT"),
        ("next idea", "NEXT_CONCEPT"),
        ("next point", "NEXT_CONCEPT"),
        ("previous concept", "PREV_CONCEPT"),
        ("previous idea", "PREV_CONCEPT"),
        ("last point", "PREV_CONCEPT"),
        ("take me home", "OPEN_DASHBOARD"),
        ("go to home screen", "OPEN_DASHBOARD"),
        ("back to main menu", "OPEN_DASHBOARD"),
        ("let's study science", "OPEN_LESSON"),
        ("read it to me", "READ_LESSON"),
        ("narrate lesson", "READ_LESSON"),
        ("read this aloud please", "READ_LESSON"),
        ("let's practice", "OPEN_QUIZ"),
        ("test my knowledge", "OPEN_QUIZ"),
        ("quiz me", "OPEN_QUIZ"),
        ("pick a", "SELECT_OPTION_A"),
        ("choose option c please", "SELECT_OPTION_C"),
        ("i pick option d", "SELECT_OPTION_D"),
        ("lock in my answer", "SUBMIT_ANSWER"),
        ("final answer", "SUBMIT_ANSWER"),
        ("submit this", "SUBMIT_ANSWER"),
        ("how many points do i have", "SHOW_PROGRESS"),
        ("view my stats", "SHOW_PROGRESS"),
        ("say that again", "REPEAT"),
        ("pardon", "REPEAT"),
        ("hush", "STOP_SPEAKING"),
        ("pause voice", "STOP_LISTENING"),
        ("how do i use this", "HELP"),
        ("instructions please", "HELP"),
    ],
)
def test_interpret_m07_english_natural_language_commands(
    client, spoken: str, expected_command: str
) -> None:
    """M07: Fast deterministic intent parsing of natural conversational English commands."""
    response = client.post("/api/voice/interpret", json={"text": spoken})

    assert response.status_code == 200
    data = response.json()
    assert data["intent"] == "command"
    assert data["command"] == expected_command


# ─── M07: New conversational command variants ─────────────────────────────────

@pytest.mark.parametrize(
    ("spoken", "expected_command"),
    [
        ("explain this again", "EXPLAIN_AGAIN"),
        ("can you explain that again", "EXPLAIN_AGAIN"),
        ("say it again", "REPEAT"),
        ("once more", "REPEAT"),
        ("could you give me a clue", "HINT"),
        ("could you give me a hint", "HINT"),
        ("can i get a hint", "HINT"),
        ("hint please", "HINT"),
        ("clue please", "HINT"),
        ("what does option a say", "READ_OPTION_A"),
        ("what does option c say", "READ_OPTION_C"),
        ("read the choices", "READ_OPTIONS"),
        ("read the options", "READ_OPTIONS"),
    ],
)
def test_interpret_m07_new_conversational_variants(
    client, spoken: str, expected_command: str
) -> None:
    """M07: Additional conversational English variants resolve deterministically."""
    response = client.post("/api/voice/interpret", json={"text": spoken})
    assert response.status_code == 200
    data = response.json()
    assert data["intent"] == "command"
    assert data["command"] == expected_command


# ─── M07: Context validation ──────────────────────────────────────────────────

def test_interpret_still_recognises_core_commands_after_m07_extension(client) -> None:
    """Regression: M07 extensions must not break original commands."""
    cases = [
        ("next question", "NEXT_QUESTION"),
        ("open dashboard", "OPEN_DASHBOARD"),
        ("stop speaking", "STOP_SPEAKING"),
        ("submit answer", "SUBMIT_ANSWER"),
        ("show my progress", "SHOW_PROGRESS"),
        ("go back", "GO_BACK"),
    ]
    for spoken, expected in cases:
        resp = client.post("/api/voice/interpret", json={"text": spoken})
        assert resp.status_code == 200
        assert resp.json()["command"] == expected, f"Failed for '{spoken}'"


def test_educational_questions_remain_non_executable_after_m07(client) -> None:
    """Regression M07: Questions must not produce executable commands."""
    questions = [
        "What is photosynthesis?",
        "How does the water cycle work?",
        "Why do objects fall?",
        "What is the capital of Tamil Nadu?",
    ]
    for q in questions:
        resp = client.post("/api/voice/interpret", json={"text": q})
        assert resp.json()["command"] is None, f"Question '{q}' should not produce a command"
        assert resp.json()["intent"] == "question"

@pytest.mark.parametrize(
    "spoken",
    ["don't submit my answer", "do not submit my answer", "please don't submit", "never submit answer", "don't go back"],
)
def test_negated_request_never_runs_the_command(client, spoken: str) -> None:
    resp = client.post(
        "/api/voice/interpret", json={"text": spoken, "context": {"active_quiz": True, "screen": "/quiz"}}
    )
    assert resp.status_code == 200
    assert resp.json()["command"] is None


@pytest.mark.parametrize(
    "text",
    ["no submit answer", "no submit", "nah submit answer", "submit my answers later", "no option b", "nah option b"],
)
def test_possible_refusal_or_near_match_never_submits_or_selects(text: str) -> None:
    command = interpret_text(text, active_quiz=True).command
    assert command is None or not command.startswith(("SUBMIT", "CONFIRM", "SELECT_OPTION")), command


@pytest.mark.parametrize(
    "text", ["submt my answer", "summit my answer", "submit the anser", "log outt", "sign ouut", "logg out"]
)
def test_words_that_only_resemble_submit_or_sign_out_do_nothing(text: str) -> None:
    assert interpret_text(text, active_quiz=True).command is None


def test_correction_after_no_reaches_the_quiz() -> None:
    result = interpret_text("No, option C.", active_quiz=True)
    assert (result.command, result.intent) == (None, "quiz_answer")


# The question on screen, read aloud, and a question about the same lesson.
QUIZ_QUESTIONS = ["Which is the largest species of sea turtle?", "what is evaporation"]


@pytest.mark.parametrize("text", QUIZ_QUESTIONS)
@pytest.mark.parametrize("quiz", [{"question_open": True}, {}])
def test_a_lesson_cannot_give_away_an_open_quiz_question(client, text, quiz) -> None:
    reply = client.post(
        "/api/voice/interpret", json={"text": text, "context": {"active_quiz": True, "screen": "/quiz", **quiz}}
    ).json()
    assert reply["intent"] == "question"
    assert reply["command"] is None
    assert reply["source"] is None
    assert reply["response"].startswith("I can answer lesson questions after you submit")


@pytest.mark.parametrize("text", QUIZ_QUESTIONS)
@pytest.mark.parametrize(
    "context", [{"active_quiz": True, "screen": "/quiz", "question_open": False}, {"screen": "/dashboard"}]
)
def test_lesson_questions_are_answered_outside_an_open_question(client, text, context) -> None:
    reply = client.post("/api/voice/interpret", json={"text": text, "context": context}).json()
    assert reply["source"] is not None
