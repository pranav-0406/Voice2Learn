"""An answer is graded once, and its result can be read again without sending it again."""

from concurrent.futures import ThreadPoolExecutor
import sqlite3
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app

QUESTION = "matter-gas-space"
RIGHT = "Its particles spread out"
WRONG = "It has a fixed shape"


@pytest.fixture
def api(tmp_path, monkeypatch):
    path = tmp_path / "quiz-delivery.sqlite3"
    monkeypatch.setenv("VOICE2LEARN_DATABASE_PATH", str(path))
    get_settings.cache_clear()
    with TestClient(app) as client:
        yield client, path
    get_settings.cache_clear()


def sign_up(client, nickname="Synthetic one"):
    body = client.post("/api/auth/register", json={"nickname": nickname, "pin": "1234"}).json()
    return body["student"]["id"], {"Authorization": f"Bearer {body['access_token']}"}


def send(client, learner, headers, value, attempt_id=None):
    payload = {"learner_id": learner, "question_id": QUESTION, "answer": value}
    if attempt_id:
        payload["attempt_id"] = attempt_id
    response = client.post("/api/quiz/answer", json=payload, headers=headers)
    assert response.status_code == 200
    return response.json()


def look_up(client, learner, headers, attempt_id):
    return client.get(f"/api/quiz/attempts/{attempt_id}?learner_id={learner}", headers=headers)


def stored(path):
    with sqlite3.connect(path) as connection:
        return (
            connection.execute("SELECT id, submitted_answer, is_correct, points_awarded FROM attempts").fetchall(),
            connection.execute("SELECT points, correct_streak, incorrect_streak, ability FROM learners").fetchall(),
        )


@pytest.mark.parametrize(("value", "correct", "points"), [(RIGHT, True, 15), (WRONG, False, 0)])
def test_a_saved_answer_can_be_looked_up_without_changing_anything(api, value, correct, points):
    client, path = api
    learner, headers = sign_up(client)
    attempt = str(uuid4())
    sent = send(client, learner, headers, value, attempt)
    before = stored(path)

    response = look_up(client, learner, headers, attempt)

    assert response.status_code == 200
    assert response.json()["result"] == sent
    assert (sent["correct"], sent["points_awarded"], sent["duplicate_submission"]) == (correct, points, False)
    assert stored(path) == before


def test_an_answer_that_was_never_saved_is_reported_as_not_saved(api):
    client, _ = api
    learner, headers = sign_up(client)
    response = look_up(client, learner, headers, uuid4())
    assert response.status_code == 200
    assert response.json() == {"result": None}


def test_only_the_learner_who_sent_an_answer_can_look_it_up(api):
    client, _ = api
    owner, owner_headers = sign_up(client)
    other, other_headers = sign_up(client, "Synthetic two")
    attempt = str(uuid4())
    send(client, owner, owner_headers, RIGHT, attempt)

    assert look_up(client, other, other_headers, attempt).json() == {"result": None}
    assert look_up(client, owner, other_headers, attempt).status_code == 403
    assert look_up(client, owner, {}, attempt).status_code == 401


def test_the_same_attempt_sent_twice_returns_the_same_result_and_counts_once(api):
    client, path = api
    learner, headers = sign_up(client)
    attempt = str(uuid4())
    first = send(client, learner, headers, RIGHT, attempt)
    before = stored(path)
    assert send(client, learner, headers, RIGHT, attempt) == first
    assert stored(path) == before


@pytest.mark.parametrize(("first", "second", "correct"), [(RIGHT, WRONG, True), (WRONG, RIGHT, False)])
@pytest.mark.parametrize("same_id", [False, True])
def test_a_different_answer_is_reported_as_already_answered(api, first, second, correct, same_id):
    client, path = api
    learner, headers = sign_up(client)
    attempt = str(uuid4())
    send(client, learner, headers, first, attempt)
    before = stored(path)

    result = send(client, learner, headers, second, attempt if same_id else str(uuid4()))

    assert result["duplicate_submission"] is True
    assert result["recorded_answer"] == first
    assert result["correct"] is correct
    assert result["points_awarded"] == 0
    assert stored(path) == before


def test_two_tabs_at_the_same_moment_save_one_answer(api):
    client, path = api
    learner, headers = sign_up(client)
    values = [RIGHT, WRONG] * 4
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(lambda value: send(client, learner, headers, value, str(uuid4())), values))
    counted = [result for result in results if not result["duplicate_submission"]]
    assert len(counted) == 1
    attempts, learners = stored(path)
    assert len(attempts) == 1
    assert learners[0][0] == attempts[0][3] == counted[0]["points_awarded"]
    assert {result["recorded_answer"] for result in results if result["duplicate_submission"]} == {attempts[0][1]}
