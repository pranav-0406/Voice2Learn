"""The server must work with no internet: any connection to another computer fails the test."""

import socket
import sys
import types

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.main import app
from app.stt.provider import MODEL_FILES, FasterWhisperProvider, STTModelError, get_stt_provider


@pytest.fixture
def outside_connections(monkeypatch):
    attempts: list[str] = []
    real_connect, real_lookup = socket.socket.connect, socket.getaddrinfo

    def is_local(host) -> bool:
        return host in (None, "localhost", "testserver", "::1") or str(host).startswith("127.")

    def connect(self, address):
        if isinstance(address, tuple) and not is_local(address[0]):
            attempts.append(str(address))
            raise OSError("no internet")
        return real_connect(self, address)

    def lookup(host, *args, **kwargs):
        if not is_local(host):
            attempts.append(str(host))
            raise socket.gaierror("no internet")
        return real_lookup(host, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket, "getaddrinfo", lookup)
    return attempts


def test_sign_in_lessons_quiz_and_restart_need_no_internet(tmp_path, monkeypatch, outside_connections) -> None:
    monkeypatch.setenv("VOICE2LEARN_DATABASE_PATH", str(tmp_path / "offline.sqlite3"))
    for name in ("GROQ_API_KEY", "VOICE2LEARN_GROQ_API_KEY", "VOICE2LEARN_OLLAMA_MODEL"):
        monkeypatch.setenv(name, "")
    get_settings.cache_clear()
    account = {"nickname": "synthetic-offline", "pin": "4321"}
    with TestClient(app) as client:
        student = client.post("/api/auth/register", json=account).json()
        headers = {"Authorization": f"Bearer {student['access_token']}"}
        learner = student["student"]["id"]
        assert client.get("/api/curriculum/concepts/math-ch01-c01/lesson").status_code == 200
        question = client.get(
            "/api/quiz/next", params={"learner_id": learner, "subject": "science"}, headers=headers
        ).json()["question"]
        answer = {"learner_id": learner, "question_id": question["id"], "answer": question["choices"][0]}
        assert client.post("/api/quiz/answer", json=answer, headers=headers).status_code == 200
        for path, body in (("voice/interpret", {"text": "what is photosynthesis?"}), ("agent/run", {"prompt": "open quiz"})):
            assert client.post(f"/api/{path}", json=body, headers=headers).status_code == 200
    # Start again with the same database and the same session.
    with TestClient(app) as client:
        assert client.post("/api/auth/login", json=account).status_code == 200
        topics = client.get(f"/api/progress/{learner}", headers=headers).json()["topics"]
        assert sum(topic["attempts"] for topic in topics) == 1
    get_settings.cache_clear()
    assert outside_connections == []


LEGACY_CLOUD_SETTINGS = {
    "STT_PROVIDER": "groq",
    "GROQ_API_KEY": "fake-key-for-tests",
    "VOICE2LEARN_GROQ_API_KEY": "fake-key-for-tests",
    "VOICE2LEARN_OLLAMA_MODEL": "gpt-oss:120b-cloud",
}


@pytest.fixture
def local_whisper(monkeypatch, tmp_path):
    """A stand-in for the model on disk. It records how it was asked for."""
    requested: list[tuple[str, bool]] = []
    for name in MODEL_FILES:
        (tmp_path / name).write_text("{}")

    class FakeWhisperModel:
        def __init__(self, folder, **options) -> None:
            assert folder == str(tmp_path)

        def transcribe(self, path, **options):
            return [types.SimpleNamespace(text="tell me something about cricket")], types.SimpleNamespace(duration=1.0)

    module = types.ModuleType("faster_whisper")
    module.WhisperModel = FakeWhisperModel
    module.download_model = lambda size, local_files_only: requested.append((size, local_files_only)) or str(tmp_path)
    monkeypatch.setitem(sys.modules, "faster_whisper", module)
    return types.SimpleNamespace(folder=tmp_path, requested=requested)


def test_old_cloud_settings_send_nothing_out(tmp_path, monkeypatch, outside_connections, local_whisper) -> None:
    """A key that is still in the environment is not permission to use it."""
    monkeypatch.setenv("VOICE2LEARN_DATABASE_PATH", str(tmp_path / "legacy.sqlite3"))
    monkeypatch.delenv("VOICE2LEARN_CLOUD_AI", raising=False)
    monkeypatch.delenv("VOICE2LEARN_STT_PROVIDER", raising=False)
    for name, value in LEGACY_CLOUD_SETTINGS.items():
        monkeypatch.setenv(name, value)
    get_settings.cache_clear()
    get_stt_provider.cache_clear()
    with TestClient(app) as client:
        student = client.post("/api/auth/register", json={"nickname": "synthetic-legacy", "pin": "4321"}).json()
        headers = {"Authorization": f"Bearer {student['access_token']}"}
        assert client.post("/api/voice/prepare", headers=headers).json() == {"provider": "local", "state": "loaded"}
        heard = client.post(
            "/api/voice/transcribe", files={"audio": ("a.wav", b"RIFF synthetic", "audio/wav")}, headers=headers
        ).json()["text"]
        assert client.post("/api/voice/interpret", json={"text": heard}, headers=headers).status_code == 200
        assert client.post("/api/agent/run", json={"prompt": heard}, headers=headers).status_code == 200
        answer = client.post("/api/curriculum/ask", json={"question": "who won the cricket match"}, headers=headers)
        assert answer.json()["supported"] is False
        health = client.get("/api/health").json()
    get_settings.cache_clear()
    get_stt_provider.cache_clear()
    assert outside_connections == []
    assert health["offline"] is True
    assert health["speech"] == {"provider": "local", "state": "loaded"}
    assert health["language_model"] == {"provider": "none", "state": "not_configured"}


@pytest.mark.parametrize(
    ("url", "model", "allowed"),
    [
        ("http://127.0.0.1:11434", "gemma3:4b", True),
        ("http://localhost:11434", "gemma3:4b", True),
        # Ollama passes these prompts on to its own cloud.
        ("http://127.0.0.1:11434", "gpt-oss:120b-cloud", False),
        ("http://192.168.1.20:11434", "gemma3:4b", False),
        ("https://ollama.example", "gemma3:4b", False),
    ],
)
def test_ollama_counts_as_local_only_on_this_computer(url, model, allowed) -> None:
    assert (Settings(ollama_base_url=url, ollama_model=model).ollama_model is not None) is allowed
    assert Settings(cloud_ai=True, ollama_base_url=url, ollama_model=model).ollama_model == model


def test_the_speech_model_is_only_taken_from_this_computer(local_whisper) -> None:
    provider = FasterWhisperProvider(Settings())
    provider.prepare()
    provider.prepare()
    assert local_whisper.requested == [("small", True)]
    assert provider.state() == "loaded"


@pytest.mark.parametrize("missing", MODEL_FILES)
def test_an_incomplete_speech_model_is_reported_and_not_completed(local_whisper, outside_connections, missing) -> None:
    (local_whisper.folder / missing).unlink()
    provider = FasterWhisperProvider(Settings())
    with pytest.raises(STTModelError):
        provider.prepare()
    assert provider.state() == "unavailable"
    assert outside_connections == []
