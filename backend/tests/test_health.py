from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.main import app
from app.stt.provider import FasterWhisperProvider, GroqWhisperProvider, get_stt_provider

client = TestClient(app)


@pytest.fixture
def server(tmp_path, monkeypatch):
    """A server with its own database and the given speech service."""
    monkeypatch.setenv("VOICE2LEARN_DATABASE_PATH", str(tmp_path / "health.sqlite3"))
    get_settings.cache_clear()

    def use(speech, **settings):
        app.dependency_overrides[get_stt_provider] = lambda: speech
        if settings:
            app.dependency_overrides[get_settings] = lambda: Settings(**settings)

    yield use
    app.dependency_overrides.clear()
    get_settings.cache_clear()


def speech(state: str):
    return SimpleNamespace(name="local", state=lambda: state)


@pytest.mark.parametrize("state", ["loaded", "available", "unknown", "unavailable"])
def test_health_reports_what_the_speech_service_reports(server, state) -> None:
    server(speech(state))
    with TestClient(app) as started:
        health = started.get("/api/health").json()
    works = state != "unavailable"
    assert health == {
        "status": "ok" if works else "degraded",
        "message": "Voice2Learn is running" if works else "Voice2Learn is running, but a part of it is missing",
        "offline": True,
        "speech": {"provider": "local", "state": state},
        "language_model": {"provider": "none", "state": "not_configured"},
        "lessons": "ready",
    }


def test_health_notices_missing_lessons(server) -> None:
    server(speech("loaded"))
    health = client.get("/api/health").json()
    assert (health["status"], health["lessons"]) == ("degraded", "missing")


def test_health_loads_nothing_and_shows_no_paths_or_keys(server, tmp_path) -> None:
    folder = tmp_path / "private-model-folder"
    folder.mkdir()
    local = FasterWhisperProvider(Settings(stt_model_size=str(folder)))
    server(local)
    reply = client.get("/api/health")
    assert reply.json()["speech"]["state"] == "unavailable"
    for name in ("config.json", "model.bin", "tokenizer.json"):
        (folder / name).write_text("{}")
    reply = client.get("/api/health")
    assert reply.json()["speech"]["state"] == "available"
    assert local._model is None
    assert "private-model-folder" not in reply.text


def test_health_does_not_guess_whether_a_cloud_service_works(server) -> None:
    cloud = {"cloud_ai": True, "stt_provider": "groq", "groq_api_key": "fake-key-for-tests"}
    server(GroqWhisperProvider(Settings(**cloud)), **cloud)
    reply = client.get("/api/health")
    assert reply.json()["offline"] is False
    assert reply.json()["speech"] == {"provider": "groq", "state": "unknown"}
    assert reply.json()["language_model"] == {"provider": "groq", "state": "unknown"}
    assert "fake-key" not in reply.text


def test_cors_allows_local_vite_origin() -> None:
    response = client.options(
        "/api/health",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
