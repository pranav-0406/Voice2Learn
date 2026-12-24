"""Who may read or change a learner's data. These tests use real tokens."""

import re

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app.core import security
from app.core.config import get_settings
from app.core.security import create_access_token, hash_pin
from app.core.throttle import FREE_ATTEMPTS, LONGEST_WAIT_SECONDS, SignInThrottle
from app.db.database import Database
from app.main import app

PUBLISHED_KEY = "voice2learn-development-secret-key-class6"

# Everything else must need a token. Add a route here only if it exposes no
# learner data and cannot run speech recognition or a language model.
PUBLIC_ROUTES = {
    ("GET", "/api/health"),
    ("POST", "/api/auth/register"),
    ("POST", "/api/auth/login"),
    ("GET", "/api/subjects"),
    ("GET", "/api/lessons/{lesson_id}"),
    ("GET", "/api/curriculum/subjects"),
    ("GET", "/api/curriculum/subjects/{subject_id}"),
    ("GET", "/api/curriculum/subjects/{subject_id}/terms/{term}"),
    ("GET", "/api/curriculum/chapters/{chapter_id}"),
    ("GET", "/api/curriculum/concepts/{concept_id}"),
    ("GET", "/api/curriculum/concepts/{concept_id}/lesson"),
    ("POST", "/api/curriculum/resolve"),
}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("VOICE2LEARN_DATABASE_PATH", str(tmp_path / "auth.sqlite3"))
    monkeypatch.delenv("VOICE2LEARN_SECRET_KEY", raising=False)
    get_settings.cache_clear()
    with TestClient(app) as test_client:
        yield test_client
    get_settings.cache_clear()


def register(client: TestClient, nickname: str, pin: str = "4321") -> tuple[str, dict[str, str]]:
    body = client.post("/api/auth/register", json={"nickname": nickname, "pin": pin}).json()
    return body["student"]["id"], {"Authorization": f"Bearer {body['access_token']}"}


def login(client: TestClient, nickname: str, pin: str):
    return client.post("/api/auth/login", json={"nickname": nickname, "pin": pin})


def all_routes() -> list[tuple[str, str]]:
    return [
        (method, route.path)
        for route in app.routes
        if isinstance(route, APIRoute)
        for method in sorted(route.methods)
    ]


def test_every_route_is_either_listed_as_public_or_needs_a_token(client) -> None:
    open_routes = set()
    for method, path in all_routes():
        response = client.request(method, re.sub(r"{\w+}", "1", path))
        if response.status_code != 401:
            open_routes.add((method, path))
    assert open_routes == PUBLIC_ROUTES


def test_learner_cannot_read_or_change_another_learners_record(client) -> None:
    victim, victim_auth = register(client, "Victim")
    _, other_auth = register(client, "Other")
    position = {
        "learner_id": victim, "subject_id": "science", "chapter_id": "sci-term1-ch01", "concept_id": "sci-ch01-c01",
    }
    answer = {"learner_id": victim, "question_id": "matter-solid-shape", "answer": "solid"}

    attempts = [
        client.get(f"/api/progress/{victim}", headers=other_auth),
        client.get(f"/api/progress/{victim}/position", headers=other_auth),
        client.get(f"/api/quiz/next?learner_id={victim}&subject=science", headers=other_auth),
        client.post("/api/quiz/answer", json=answer, headers=other_auth),
        client.post("/api/progress/position", json=position, headers=other_auth),
    ]

    assert [response.status_code for response in attempts] == [403] * 5
    progress = client.get(f"/api/progress/{victim}", headers=victim_auth).json()
    assert progress["points"] == 0
    assert client.get(f"/api/progress/{victim}/position", headers=victim_auth).json() is None


def test_learner_can_use_their_own_record(client) -> None:
    learner, auth = register(client, "Asha")
    answer = {"learner_id": learner, "question_id": "matter-solid-shape", "answer": "solid"}
    assert client.post("/api/quiz/answer", json=answer, headers=auth).json()["correct"] is True
    assert client.get(f"/api/progress/{learner}", headers=auth).json()["points"] > 0


def test_agent_ignores_a_learner_id_sent_by_the_browser(client) -> None:
    victim, victim_auth = register(client, "Victim")
    _, other_auth = register(client, "Other")
    client.post(
        "/api/progress/position",
        json={"learner_id": victim, "subject_id": "science", "chapter_id": "sci-term1-ch02", "concept_id": "sci-ch02-c01"},
        headers=victim_auth,
    )
    request = {"prompt": "Let's continue learning", "context": {"learner_id": victim}}

    own = client.post("/api/agent/run", json=request, headers=victim_auth).json()
    stolen = client.post("/api/agent/run", json=request, headers=other_auth).json()

    assert own["target_url"] == "/concept/sci-ch02-c01"
    assert stolen["target_url"] != "/concept/sci-ch02-c01"


@pytest.mark.parametrize("change", ["expired", "published key", "no pin version", "edited"])
def test_unusable_tokens_are_rejected(client, monkeypatch, change: str) -> None:
    learner, auth = register(client, "Asha")
    token = auth["Authorization"].removeprefix("Bearer ")
    claims = security.decode_access_token(token)
    if change == "expired":
        token = create_access_token(claims, expires_delta_seconds=-10)
    elif change == "no pin version":
        token = create_access_token({"sub": learner})
    elif change == "edited":
        token = token[:-4] + ("AAAA" if token[-4:] != "AAAA" else "BBBB")
    else:
        monkeypatch.setattr(security, "_signing_key", lambda: PUBLISHED_KEY.encode())
        token = create_access_token(claims)
        monkeypatch.undo()
    response = client.get(f"/api/progress/{learner}", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401


def test_signing_key_is_private_to_the_installation_and_survives_restart(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("VOICE2LEARN_DATABASE_PATH", str(tmp_path / "a" / "db.sqlite3"))
    monkeypatch.setenv("VOICE2LEARN_SECRET_KEY", PUBLISHED_KEY)
    get_settings.cache_clear()
    first = security._signing_key()
    security._local_key.cache_clear()
    assert security._signing_key() == first != PUBLISHED_KEY.encode()

    monkeypatch.setenv("VOICE2LEARN_DATABASE_PATH", str(tmp_path / "b" / "db.sqlite3"))
    get_settings.cache_clear()
    assert security._signing_key() != first

    monkeypatch.setenv("VOICE2LEARN_SECRET_KEY", "a-key-chosen-by-the-operator-000000")
    get_settings.cache_clear()
    assert security._signing_key() == b"a-key-chosen-by-the-operator-000000"
    get_settings.cache_clear()


def test_repeated_wrong_pins_are_slowed_down(client) -> None:
    register(client, "Asha", "4321")
    for _ in range(FREE_ATTEMPTS):
        assert login(client, "Asha", "0000").status_code == 401
    # Changing the case or adding spaces does not avoid the wait.
    blocked = login(client, " ASHA ", "4321")
    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) > 0
    assert "adult can reset" in blocked.json()["detail"]


def test_mistakes_are_forgotten_after_a_correct_pin(client) -> None:
    register(client, "Asha", "4321")
    for _ in range(3):
        for _ in range(FREE_ATTEMPTS - 1):
            login(client, "Asha", "0000")
        assert login(client, "Asha", "4321").status_code == 200


def test_waits_grow_and_then_end() -> None:
    now = [0.0]
    throttle = SignInThrottle(clock=lambda: now[0])
    waits = []
    for _ in range(FREE_ATTEMPTS + 8):
        throttle.record_failure("asha")
        waits.append(throttle.seconds_to_wait("asha"))
        now[0] += waits[-1]
    assert waits[: FREE_ATTEMPTS - 1] == [0] * (FREE_ATTEMPTS - 1)
    assert waits[FREE_ATTEMPTS - 1 : FREE_ATTEMPTS + 2] == [30, 60, 120]
    assert waits[-1] == LONGEST_WAIT_SECONDS
    assert throttle.seconds_to_wait("asha") == 0


def test_new_pin_keeps_progress_and_ends_old_sessions(client) -> None:
    learner, old_auth = register(client, "Asha", "4321")
    answer = {"learner_id": learner, "question_id": "matter-solid-shape", "answer": "solid"}
    points = client.post("/api/quiz/answer", json=answer, headers=old_auth).json()["points_awarded"]

    database = Database(get_settings().database_path)
    assert database.set_learner_pin(learner, hash_pin("8765")) is True

    assert client.get(f"/api/progress/{learner}", headers=old_auth).status_code == 401
    assert login(client, "Asha", "4321").status_code == 401
    session = login(client, "Asha", "8765").json()
    assert session["student"]["id"] == learner
    auth = {"Authorization": f"Bearer {session['access_token']}"}
    assert client.get(f"/api/progress/{learner}", headers=auth).json()["points"] == points


def test_older_profile_without_a_pin_can_be_claimed_with_its_data(client) -> None:
    database = Database(get_settings().database_path)
    database.create_learner("11111111-1111-4111-8111-111111111111", "Ravi", "6-7", "2026-10-01T00:00:00+00:00")
    assert login(client, "Ravi", "4321").status_code == 401
    assert [row["nickname"] for row in database.find_learners("ravi")] == ["Ravi"]
    assert database.set_learner_pin("11111111-1111-4111-8111-111111111111", hash_pin("4321")) is True
    assert login(client, "Ravi", "4321").json()["student"]["id"] == "11111111-1111-4111-8111-111111111111"


def test_pin_cannot_be_set_when_the_nickname_belongs_to_someone_else(client) -> None:
    database = Database(get_settings().database_path)
    database.create_learner("22222222-2222-4222-8222-222222222222", "Ravi", "6-7", "2026-10-01T00:00:00+00:00")
    register(client, "ravi")
    assert database.set_learner_pin("22222222-2222-4222-8222-222222222222", hash_pin("4321")) is False
    assert database.set_learner_pin("unknown", hash_pin("4321")) is False
