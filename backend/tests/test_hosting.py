"""Limits and headers that matter once more than one learner uses the server."""

import asyncio
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routes.voice import get_speech_queue
from app.core.config import Settings, get_settings
from app.main import app
from app.stt.provider import FasterWhisperProvider, STTAudioTooLongError, TranscriptionResult, get_stt_provider
from app.stt.queue import ClientLeftError, SpeechBusyError, SpeechQueue
from app.web import PAGE_HEADERS, PrivateReplies, add_web_pages


async def stays() -> bool:
    return False


def test_recordings_wait_their_turn_and_the_rest_are_turned_away() -> None:
    async def run() -> None:
        queue = SpeechQueue(at_once=1, may_wait=2)
        order: list[str] = []
        busy = asyncio.Event()

        async def speak(name: str) -> None:
            async with queue.place(stays):
                order.append(name)
                await busy.wait()

        tasks = []
        for name in "abc":
            tasks.append(asyncio.create_task(speak(name)))
            await asyncio.sleep(0)
        with pytest.raises(SpeechBusyError):
            await speak("d")
        assert order == ["a"]
        busy.set()
        await asyncio.gather(*tasks)
        assert order == ["a", "b", "c"]
        await speak("e")

    asyncio.run(run())


def test_a_learner_who_leaves_gives_up_the_place() -> None:
    async def run() -> None:
        queue = SpeechQueue(at_once=1, may_wait=1)

        async def left() -> bool:
            return True

        async with queue.place(stays):
            with pytest.raises(ClientLeftError):
                async with queue.place(left):
                    pytest.fail("This recording must not be recognised")
            # The place is free again.
            waiting = asyncio.create_task(queue.place(stays).__aenter__())
            await asyncio.sleep(0)
            assert not waiting.done()
            waiting.cancel()

    asyncio.run(run())


def test_a_failure_does_not_block_the_queue() -> None:
    async def run() -> None:
        queue = SpeechQueue(at_once=1, may_wait=0)
        for _ in range(3):
            with pytest.raises(ValueError):
                async with queue.place(stays):
                    raise ValueError
        async with queue.place(stays):
            pass

    asyncio.run(run())


@pytest.fixture
def server(tmp_path, monkeypatch, signed_in):
    monkeypatch.setenv("VOICE2LEARN_DATABASE_PATH", str(tmp_path / "hosting.sqlite3"))
    get_settings.cache_clear()
    with TestClient(app) as client:
        yield client
    get_settings.cache_clear()
    for dependency in (get_stt_provider, get_speech_queue, get_settings):
        app.dependency_overrides.pop(dependency, None)


def send(client: TestClient, content: bytes = b"RIFF synthetic"):
    return client.post("/api/voice/transcribe", files={"audio": ("a.wav", content, "audio/wav")})


def test_a_busy_server_says_when_to_try_again_and_still_shows_lessons(server) -> None:
    release, started = threading.Event(), threading.Event()

    def transcribe(path):
        started.set()
        release.wait(10)
        return TranscriptionResult("next", "en", 1.0, "small", "cpu")

    queue = SpeechQueue(at_once=1, may_wait=0)
    app.dependency_overrides[get_stt_provider] = lambda: SimpleNamespace(transcribe=transcribe)
    app.dependency_overrides[get_speech_queue] = lambda: queue
    with ThreadPoolExecutor() as pool:
        first = pool.submit(send, server)
        assert started.wait(10)
        second = send(server)
        assert second.status_code == 429
        assert second.headers["Retry-After"] == "1"
        assert server.get("/api/curriculum/subjects").status_code == 200
        release.set()
        assert first.result().json()["text"] == "next"
    assert send(server).status_code == 200


def test_a_large_upload_is_refused_before_it_is_stored(server, monkeypatch) -> None:
    app.dependency_overrides[get_stt_provider] = lambda: pytest.fail("Not even the route may run")
    seconds = time.perf_counter()
    # The app reads its limit once, when it starts.
    limit = get_settings().stt_max_upload_bytes
    reply = send(server, b"0" * (limit + 1024 * 1024))
    assert reply.status_code == 413
    assert time.perf_counter() - seconds < 5

    def without_a_length():
        for _ in range(limit // 100_000 + 2):
            yield b"0" * 100_000

    reply = server.post("/api/voice/interpret", content=without_a_length(), headers={"Content-Type": "application/json"})
    assert reply.status_code == 413


def test_a_recording_longer_than_a_request_is_not_recognised(tmp_path) -> None:
    provider = FasterWhisperProvider(Settings(stt_max_seconds=30))

    def segments():
        pytest.fail("The words must not be worked out")
        yield

    provider._model = SimpleNamespace(transcribe=lambda *a, **k: (segments(), SimpleNamespace(duration=31.0)))
    with pytest.raises(STTAudioTooLongError):
        provider.transcribe(tmp_path / "long.wav")


@pytest.fixture
def pages(tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<title>Voice2Learn</title>")
    (tmp_path / "assets" / "index-abc.js").write_text("1")
    site = FastAPI()
    site.add_middleware(PrivateReplies)
    site.get("/api/health")(lambda: {"status": "ok"})
    add_web_pages(site, tmp_path)
    return TestClient(site)


@pytest.mark.parametrize("address", ["/", "/quiz", "/concept/sci-ch01-c01"])
def test_every_page_address_opens_the_app_with_strict_headers(pages, address) -> None:
    reply = pages.get(address)
    assert reply.status_code == 200
    assert "<title>Voice2Learn" in reply.text
    assert reply.headers["cache-control"] == "no-cache"
    for name, value in PAGE_HEADERS.items():
        assert reply.headers[name] == value


def test_only_files_named_by_their_content_are_cached(pages) -> None:
    assert "immutable" in pages.get("/assets/index-abc.js").headers["cache-control"]
    assert pages.get("/api/health").headers["cache-control"] == "no-store"


@pytest.mark.parametrize("address", ["/assets/index-old.js", "/api/unknown", "/missing.png", "/..%2f..%2fbackend%2f.env"])
def test_a_missing_file_is_not_answered_with_a_page(pages, address) -> None:
    assert pages.get(address).status_code == 404


def test_the_server_starts_without_built_pages(tmp_path) -> None:
    site = FastAPI()
    add_web_pages(site, tmp_path / "not-built")
    assert TestClient(site).get("/").status_code == 404
