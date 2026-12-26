"""Naming a page is not asking for it: reports, plans, second thoughts and refusals open nothing."""

from types import SimpleNamespace

import pytest

from app.agent.runtime import AgentRuntime
from app.curriculum.resolver import CurriculumResolver
from app.db.database import Database
from app.voice.meaning import _MOVES, interpret, scene_of

HOME = scene_of({"screen": "/dashboard"})
LESSON = scene_of({"screen": "/concept/sci-ch04-c01"})
QUIZ = {
    "active_quiz": True,
    "screen": "/quiz",
    "question_open": True,
    "question": "Which of these is a solid?",
    "choices": ["Water", "Ice", "Steam"],
}

MENTIONED = """
the teacher said go back
the teacher said go back to the first page
my teacher told me to open science yesterday
the book says read the next chapter
nobody said go home
we had to read the plants lesson yesterday
yesterday I opened the plants chapter
I was reading the plants lesson
I already did the science quiz
I will open science tomorrow
let us do the quiz tomorrow
the plants chapter can wait
maybe later we can open maths
I was going to say open science
I was going to say next chapter but wait
I was about to go home
I was going to log out
open science actually no
go home no wait
open maths forget it
Open the world of animals actually no stay here
if I say open geometry will you know what I mean
when I say open science it does not work
don't open science
I didn't ask to go back
I didn't say open science
the quiz can wait
""".strip().splitlines()

ASKED_FOR = """
I have a test tomorrow, open the science quiz
um open science
I said go back
don't go home, go back
no, open maths
can you please go home
let's start the quiz now
""".strip().splitlines()


def _moves(words: str, scene) -> bool:
    found = interpret(words, scene)
    return found.reply is None and (found.command in _MOVES or (found.command is None and found.request is not None and found.intent != "question"))


@pytest.mark.parametrize("scene", [HOME, LESSON], ids=["home", "lesson"])
@pytest.mark.parametrize("words", MENTIONED)
def test_a_page_that_is_only_mentioned_does_not_open(words: str, scene) -> None:
    assert not _moves(words, scene)


@pytest.mark.parametrize("scene", [HOME, LESSON], ids=["home", "lesson"])
@pytest.mark.parametrize("words", ASKED_FOR)
def test_a_request_after_a_story_still_counts(words: str, scene) -> None:
    assert _moves(words, scene)


@pytest.fixture(scope="module")
def topics(tmp_path_factory):
    database = Database(tmp_path_factory.mktemp("topics") / "new.sqlite3")
    database.initialize()
    offline = SimpleNamespace(groq_api_key=None, groq_agent_model="", groq_timeout_seconds=1)
    return AgentRuntime(database, CurriculumResolver(database), offline).topics


@pytest.mark.parametrize(
    ("words", "topic"),
    [
        ("my teacher told us to study plants so can you open that chapter", "science chapter 4"),
        ("we finished plants yesterday, open the animals chapter", "science chapter 5"),
        ("don't read the summary, open the full lesson on plants", "plants"),
    ],
)
def test_the_topic_of_the_request_is_opened(topics, words: str, topic: str) -> None:
    found = interpret(words, scene_of({"screen": "/dashboard"}, topics))
    assert found.reply is None
    assert topic in found.request


@pytest.mark.parametrize("words", ["um", "er", "uh", "hmm", "um um", "er, um", "so um", "the"])
@pytest.mark.parametrize("scene", [HOME, LESSON, scene_of(QUIZ), scene_of({**QUIZ, "asked": "submit"})])
def test_filler_alone_does_nothing(words: str, scene) -> None:
    found = interpret(words, scene)
    assert found.command is None
    assert not _moves(words, scene) or found.intent == "quiz_answer"


@pytest.mark.parametrize("words", ["open my brother's progress", "show my sister's marks", "show me Ravi's progress"])
def test_only_the_learners_own_progress_opens(words: str) -> None:
    found = interpret(words, HOME)
    assert found.command is None
    assert "your own progress" in found.reply


def test_the_own_progress_still_opens() -> None:
    assert interpret("show my progress", HOME).command == "SHOW_PROGRESS"


@pytest.mark.parametrize(
    "words",
    ["yes no wait", "submit answer no wait", "I didn't say yes", "she said yes", "don't say yes", "yes later", "my teacher said submit answer"],
)
def test_a_reported_or_withdrawn_yes_never_confirms(words: str) -> None:
    assert interpret(words, scene_of({**QUIZ, "asked": "submit"})).command not in {"CONFIRM", "SUBMIT_ANSWER"}


@pytest.mark.parametrize("asked", ["submit", "sign_out"])
@pytest.mark.parametrize(
    "words",
    [
        "Yes. No, wait.", "Yes, wait.", "Yes. No.", "Yes, sorry, no.", "Yes. Stop.", "Yes. Hold on.", "Yes... no wait.",
        "Yes, no.", "Yeah. No, no.", "Yes. Actually no.", "Yes. Sorry.", "Yes, but wait.", "Confirm. No, wait.", "Yes. Cancel.",
        "No. Yes. No.", "Yes. Not yet.", "Yes, one second.", "Yes. Don't.", "Sure. Wait.",
    ],
)
def test_a_yes_that_is_taken_back_in_the_same_breath_never_confirms(words: str, asked: str) -> None:
    assert interpret(words, scene_of({**QUIZ, "asked": asked})).command != "CONFIRM"


@pytest.mark.parametrize("asked", ["submit", "sign_out"])
@pytest.mark.parametrize("words", ["Yes.", "Yes, yes.", "Um, yes.", "Yes please.", "Yeah.", "Sorry, yes."])
def test_a_clear_yes_still_confirms(words: str, asked: str) -> None:
    assert interpret(words, scene_of({**QUIZ, "asked": asked})).command == "CONFIRM"


def test_a_page_named_by_somebody_else_does_not_open_while_the_quiz_asks() -> None:
    assert interpret("nobody said go home", scene_of({**QUIZ, "asked": "submit"})).command != "OPEN_DASHBOARD"
