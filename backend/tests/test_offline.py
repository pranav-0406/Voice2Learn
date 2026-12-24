"""The server must work with no internet: any connection to another computer fails the test."""

import socket
import sys
import types

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.main import app
from app.stt.provider import FasterWhisperProvider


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


@pytest.mark.parametrize("on_disk", [True, False])
def test_the_speech_model_is_downloaded_only_when_it_is_missing(monkeypatch, on_disk) -> None:
    calls: list[bool] = []

    class FakeWhisperModel:
        def __init__(self, size, local_files_only=False, **options) -> None:
            calls.append(local_files_only)
            if local_files_only and not on_disk:
                raise FileNotFoundError("not cached")

    module = types.ModuleType("faster_whisper")
    module.WhisperModel = FakeWhisperModel
    monkeypatch.setitem(sys.modules, "faster_whisper", module)
    FasterWhisperProvider(Settings())._get_model()
    assert calls == ([True] if on_disk else [True, False])
