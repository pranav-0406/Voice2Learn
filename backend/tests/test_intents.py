"""Wording to action: which command a sentence asks for, and when nothing may happen."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.voice.intents import BY_ID, COMMANDS, NOT_BUILT_YET, PHRASES, key
from app.voice.interpreter import NOT_YET, interpret_text


@pytest.fixture
def client(tmp_path, monkeypatch, signed_in):
    monkeypatch.setenv("VOICE2LEARN_DATABASE_PATH", str(tmp_path / "intents.sqlite3"))
    monkeypatch.delenv("VOICE2LEARN_OLLAMA_MODEL", raising=False)
    get_settings.cache_clear()
    with TestClient(app) as test_client:
        yield test_client
    get_settings.cache_clear()


def test_the_registry_is_complete_and_unambiguous() -> None:
    assert len(BY_ID) == len(COMMANDS)
    assert NOT_BUILT_YET <= set(BY_ID)
    assert all(command.help.endswith(".") for command in COMMANDS)
    assert all(key(phrase) == phrase for phrase in PHRASES)
    risky = {"SUBMIT_ANSWER", "CONFIRM", "LOG_OUT"}
    assert not any(BY_ID[command].allows_near_match for command in risky)


@pytest.mark.parametrize(
    ("spoken", "quiz", "command"),
    [
        ("Go to maths", False, "OPEN_LESSON"),
        ("Open science subject", False, "OPEN_LESSON"),
        ("Go back once", False, "GO_BACK"),
        ("Read one more time", False, "REPEAT"),
        ("Move to next question", True, "NEXT_QUESTION"),
        ("Tell me the options again", True, "READ_OPTIONS"),
        ("Read the options again", True, "READ_OPTIONS"),
        ("What was the third option?", True, "READ_OPTION_C"),
        ("Go down little bit", False, "SCROLL_DOWN_LITTLE"),
        ("Can you explain this again", False, "EXPLAIN_AGAIN"),
        ("Wait wait", False, "PAUSE_READING"),
        ("Show the submit button", True, "SHOW_SUBMIT"),
    ],
)
def test_natural_wording_finds_its_command(spoken: str, quiz: bool, command: str) -> None:
    assert interpret_text(spoken, quiz).command == command


@pytest.mark.parametrize("quiz", [True, False])
@pytest.mark.parametrize(
    "spoken",
    [
        "Don't submit",
        "I didn't say logout",
        "Anything except option B",
        "Wait, not that one",
        "Don't go to the next question",
        "Can you tell me what submit means?",
        "What happens if I say log out?",
        "No submit",
        "My teacher said submit",
        "Go to the next previous chapter",
    ],
)
def test_these_never_act(spoken: str, quiz: bool) -> None:
    assert interpret_text(spoken, quiz).command is None


def test_a_correction_keeps_only_the_last_request() -> None:
    found = interpret_text("Go to science, no, maths", False)
    assert found.command == "OPEN_LESSON"
    assert "math" in (found.request or "") and "science" not in (found.request or "")


def test_a_command_without_a_handler_says_so(client) -> None:
    for spoken in ("scroll down", "what does scroll down mean?"):
        data = client.post("/api/voice/interpret", json={"text": spoken}).json()
        assert data["command"] is None
        assert (data["category"], data["response"]) == ("clarification", NOT_YET)


def test_a_refusal_is_answered_without_a_command(client) -> None:
    data = client.post(
        "/api/voice/interpret",
        json={"text": "don't submit", "context": {"screen": "/quiz", "active_quiz": True}},
    ).json()
    assert data["command"] is None
    assert data["category"] == "clarification" and data["response"]


@pytest.mark.parametrize(
    ("file", "enough"), [("spoken_command_cases.json", 170), ("spoken_command_cases_2.json", 130)]
)
def test_no_harmful_action_in_the_independent_cases(file: str, enough: int) -> None:
    """350 cases written without seeing this code. When first run, the new rules got 122 of 200
    and then 114 of 150 right. They were tuned on both sets afterwards, so this guards against
    going backwards. It is not a measure of how well new wording is understood."""
    cases = json.loads((Path(__file__).parent / file).read_text(encoding="utf-8"))
    heard = [(case, interpret_text(case["text"], case["quiz"]).command or "NONE") for case in cases]
    assert [case["text"] for case, command in heard if command in case["never"]] == []
    # The browser matches the words of an option itself, so a few quiz answers count as "NONE" here.
    assert sum(command in case["expected"] for case, command in heard) >= enough


@pytest.mark.parametrize(
    ("spoken", "command"),
    [
        ("show maths chapters", None),  # The curriculum resolver opens the list.
        ("We finished this chapter, open the next one", "NEXT_CHAPTER"),
        ("Scroll down, I can't see the rest", "SCROLL_DOWN"),
        ("One minute, please wait", "PAUSE_READING"),
    ],
)
def test_the_rest_of_the_sentence_counts(spoken: str, command: str | None) -> None:
    assert interpret_text(spoken, False).command == command


def test_only_the_question_is_not_the_options() -> None:
    assert interpret_text("Don't read the options again, just the question.", True).command == "READ_PROMPT"
