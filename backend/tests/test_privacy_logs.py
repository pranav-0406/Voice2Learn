"""Nothing a learner says, answers or is called may reach the server's output."""

import logging
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.stt.provider import TranscriptionResult, get_stt_provider
from app.voice import understanding
from app.voice.interpreter import interpret_text

NICKNAME = "synthetic-marigold"
PIN = "735182"
SPOKEN = "my dog is called Biscuit and I live near the lighthouse"


class SyntheticSpeech:
    def transcribe(self, audio_path: Path) -> TranscriptionResult:
        self.path = audio_path
        return TranscriptionResult(SPOKEN, "en", 1.5, "synthetic", "cpu")


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("VOICE2LEARN_DATABASE_PATH", str(tmp_path / "privacy.sqlite3"))
    for name in ("GROQ_API_KEY", "VOICE2LEARN_GROQ_API_KEY", "VOICE2LEARN_OLLAMA_MODEL"):
        monkeypatch.setenv(name, "")
    get_settings.cache_clear()
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    get_settings.cache_clear()


def assert_private(output: str, *extra: str) -> None:
    for secret in (NICKNAME, PIN, "Biscuit", "lighthouse", *extra):
        assert secret.lower() not in output.lower()


def test_a_whole_session_logs_no_learner_data_even_at_debug_level(client, caplog, capfd) -> None:
    caplog.set_level(logging.DEBUG)
    caplog.set_level(logging.DEBUG, logger="app")
    speech = SyntheticSpeech()
    app.dependency_overrides[get_stt_provider] = lambda: speech

    account = client.post("/api/auth/register", json={"nickname": NICKNAME, "pin": PIN}).json()
    client.post("/api/auth/login", json={"nickname": NICKNAME, "pin": "000000"})
    token, learner = account["access_token"], account["student"]["id"]
    client.headers["Authorization"] = f"Bearer {token}"

    heard = client.post("/api/voice/transcribe", files={"audio": ("a.webm", b"sound", "audio/webm")})
    assert heard.json()["text"] == SPOKEN
    assert not speech.path.exists(), "the recording must be deleted"
    for text in (SPOKEN, f"what is {SPOKEN}?", "option B", "open quiz"):
        assert client.post("/api/voice/interpret", json={"text": text}).status_code == 200
    assert client.post("/api/agent/run", json={"prompt": SPOKEN}).status_code == 200
    assert client.post("/api/curriculum/ask", json={"question": SPOKEN}).status_code == 200

    question = client.get("/api/quiz/next", params={"learner_id": learner, "subject": "science"}).json()["question"]
    answer = question["choices"][0]
    posted = client.post(
        "/api/quiz/answer", json={"learner_id": learner, "question_id": question["id"], "answer": answer}
    )
    assert posted.status_code == 200

    printed = "".join(capfd.readouterr())
    assert_private(printed + caplog.text, token, answer, "SELECT_OPTION")
    # Outcomes and timings are still available when someone asks for them.
    assert "speech_transcribed audio_seconds=1.5" in caplog.text
    assert "speech_interpreted intent=" in caplog.text


def test_provider_errors_that_quote_the_learner_are_not_logged(caplog, capfd) -> None:
    caplog.set_level(logging.DEBUG)
    caplog.set_level(logging.DEBUG, logger="app")

    class QuotingProvider:
        configured = True

        def answer(self, prompt: str) -> str:
            raise ValueError(f"bad request: {prompt}")

    fallback = interpret_text(SPOKEN, False)
    understanding.understand(SPOKEN, {"question": SPOKEN}, fallback, QuotingProvider())
    assert "llm_provider_unexpected_failure error=ValueError" in caplog.text
    assert_private(caplog.text + "".join(capfd.readouterr()))


def test_ordinary_requests_are_quiet_by_default(monkeypatch) -> None:
    from app.core.config import _log_level_from_environment

    monkeypatch.delenv("VOICE2LEARN_LOG_LEVEL", raising=False)
    assert _log_level_from_environment() == "WARNING"
    monkeypatch.setenv("VOICE2LEARN_LOG_LEVEL", "everything")
    assert _log_level_from_environment() == "WARNING"
    monkeypatch.setenv("VOICE2LEARN_LOG_LEVEL", "info")
    assert _log_level_from_environment() == "INFO"
