"""Spoken navigation: clear requests act, unclear ones ask, and routes match the frontend."""

import json
import re
from pathlib import Path

import pytest

from app.agent.runtime import AgentRuntime
from app.agent.schemas import AgentContext, AgentRunRequest
from app.curriculum.resolver import CurriculumResolver
from app.db.database import Database
from app.main import app
from app.voice.interpreter import Interpretation, interpret_text
from app.voice.understanding import understand

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"


@pytest.fixture(scope="module")
def database(tmp_path_factory):
    database = Database(tmp_path_factory.mktemp("navigation") / "test.sqlite3")
    database.initialize()
    return database


@pytest.fixture
def ask(database, monkeypatch):
    runtime = AgentRuntime(database, CurriculumResolver(database))
    monkeypatch.setattr(runtime, "_get_groq_client", lambda: None)

    def run(prompt: str, url: str = "/dashboard"):
        context = AgentContext(learner_id="synthetic", current_url=url)
        return runtime.run(AgentRunRequest(prompt=prompt, context=context))

    return run


@pytest.mark.parametrize(
    "heard",
    [
        "Miss told us to finish chapter two but I already did",
        "tell thatha the maths book is under the bed",
        "my score card is at home",
        "we have a science quiz at school on friday",
    ],
)
def test_naming_a_place_does_not_open_it(ask, heard: str) -> None:
    reply = ask(heard, "/dashboard?subject=science")
    assert reply.target_url is None
    assert reply.final_message


@pytest.mark.parametrize(("asked", "chapter"), [("science chapter 4", "sci-ch04"), ("open the plants chapter", "sci-ch04")])
def test_asking_for_a_chapter_still_opens_it(ask, asked: str, chapter: str) -> None:
    assert chapter in (ask(asked).target_url or "")


def command(text: str, active_quiz: bool = False) -> str | None:
    return interpret_text(text, active_quiz).command


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Home.", "OPEN_DASHBOARD"),
        ("Exit the quiz", "OPEN_DASHBOARD"),
        ("Back", "GO_BACK"),
        ("Show subjects", "SELECT_SUBJECT"),
        ("Open maths", "OPEN_LESSON"),
        ("Open social science", "OPEN_LESSON"),
        ("Go to the English lessons", "OPEN_LESSON"),
        ("Next chapter", "NEXT_CHAPTER"),
        ("Go to the previous unit", "PREV_CHAPTER"),
        ("Next lesson", "NEXT_CONCEPT"),
        ("Repeat point", "REPEAT_POINT"),
        ("Open the voice assistant", "OPEN_VOICE_ASSISTANT"),
        ("Try again.", "TRY_AGAIN"),
        ("Please retry", "TRY_AGAIN"),
        ("Reload the page", "TRY_AGAIN"),
        ("Log out", "LOG_OUT"),
        ("Please sign me out", "LOG_OUT"),
        ("Start social science quiz", "OPEN_QUIZ"),
    ],
)
def test_navigation_phrases(text, expected):
    assert command(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "don't open the quiz", "I don't want a quiz", "don't log out", "open lesson or quiz",
        "open the quiz and go home", "go home and log out", "sign up", "log in", "conform", "confirms",
        "don't try again", "do not retry", "no retry", "try a grain", "I tried again",
    ],
)
def test_unclear_or_similar_words_run_no_command(text):
    assert command(text) is None


def test_quiz_choices_are_never_navigation():
    choices = json.loads((FRONTEND / "e2e" / "seeded-choices.json").read_text(encoding="utf-8"))
    texts = re.findall(r'"([^"]+)"', json.dumps(choices, ensure_ascii=False))
    assert len(texts) > 200
    assert {text: command(text, True) for text in texts if command(text, True)} == {}
    assert command("choose science", active_quiz=True) is None


@pytest.mark.parametrize("guess", ["CONFIRM", "LOG_OUT", "TRY_AGAIN"])
def test_a_language_model_cannot_confirm_or_sign_out(guess):
    class Model:
        configured = True

        def answer(self, prompt: str) -> str:
            return json.dumps({"category": "application", "command": guess, "confidence": 1.0})

    unknown = Interpretation(intent="unknown", confidence=0.2)
    result = understand("mumble", {"active_quiz": True, "screen": "/quiz"}, unknown, Model())
    assert result.interpretation.command is None


@pytest.mark.parametrize(
    ("text", "url", "target"),
    [
        ("chapter 2", "/concept/math-ch01-c01", "/concept/math-ch02-c01"),
        ("chapter two", "/dashboard?subject=english", "/concept/eng-ch02-c01"),
        ("chapter 2", "/quiz", "/concept/sci-ch02-c01"),
        ("the second chapter of maths", "/dashboard", "/concept/math-ch02-c01"),
        ("go to algebra in maths", "/dashboard", "/concept/math-ch02-c01"),
        ("go to force and motion", "/dashboard", "/concept/sci-ch02-c01"),
        ("geography unit 1", "/dashboard", "/concept/soc-ch05-c01"),
        ("civics unit 2", "/dashboard", "/concept/soc-ch08-c01"),
        ("show maths chapters", "/progress", "/dashboard?subject=mathematics"),
    ],
)
def test_chapters_open_by_number_and_topic(ask, text, url, target):
    reply = ask(text, url)
    assert (reply.status, reply.target_url) == ("completed", target)


@pytest.mark.parametrize(
    ("text", "words"),
    [
        ("chapter 2", "Which subject"),
        ("show chapters", "Which subject"),
        ("maths chapter ten", "Unit 10 does not exist"),
        ("geography unit 3", "Geography has 2 units"),
        ("open maths or english", "both Mathematics and English"),
        ("don't go home", "stayed on this page"),
        ("don't try again", "stayed on this page"),
    ],
)
def test_unclear_requests_ask_and_go_nowhere(ask, text, words):
    reply = ask(text)
    assert reply.target_url is None and reply.status == "needs_clarification"
    assert words in reply.final_message


def test_a_chapter_without_a_lesson_is_not_announced_as_opened(ask):
    reply = ask("open science unit 5")
    assert reply.target_url == "/dashboard?subject=science"
    assert "no lesson yet" in reply.final_message and "opened" not in reply.final_message


def test_resolver_accepts_every_subject_id(database):
    for subject in ("science", "mathematics", "english", "social_science"):
        assert CurriculumResolver(database).resolve(subject=subject, unit_number=1).subject_id == subject


def test_every_frontend_request_has_a_backend_route():
    source = (FRONTEND / "src" / "api.ts").read_text(encoding="utf-8")
    routes = {
        (method.upper(), re.sub(r"\{[^}]*\}", "*", path))
        for path, methods in app.openapi()["paths"].items()
        for method in methods
    }
    called = set()
    for match in re.finditer(r"""[`'](/api/[^`'?]*)""", source):
        path = re.sub(r"\$\{query\}?$", "", match[1])
        path = re.sub(r"\$\{(?:[^{}]|\{[^}]*\})*\}?", "*", path)
        posts = "method: 'POST'" in source[match.end():match.end() + 200].split("export ")[0]
        called.add(("POST" if posts else "GET", path))
    called.discard(("GET", "/api/auth/login"))  # Named again where a 401 is read.
    assert len(called) >= 19
    assert called - routes == set()
