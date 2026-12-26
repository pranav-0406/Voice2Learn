"""Longer and indirect requests, read together with what is on the screen.

The sentences here were written while the rules were made. They show that the rules do what they
say, and not how well new wording is understood. The report in docs/SPRINT_3E.md has the scores for
sentences that were locked away before.
"""

import re

import pytest

from app.voice.intents import BY_ID
from app.voice.interpreter import NEEDS_PLAIN_WORDS
from app.voice.meaning import FRAMES, IDEA_NAMES, Scene, interpret, scene_of, topics_from

TOPICS = topics_from(
    [
        ("science", 2, "force and motion", ["Force", "Types of motion"]),
        ("science", 3, "matter around us", ["Mixtures"]),
        ("science", 4, "the world of plants", ["Plant parts and functions"]),
        ("science", 5, "the world of animals", []),
        ("mathematics", 2, "introduction to algebra", ["Algebraic patterns"]),
        ("mathematics", 3, "ratio and proportion", ["Ratio"]),
        ("english", 1, "marine life and sea turtles", ["Sea turtles"]),
    ]
)
TURTLES = ("Olive Ridley", "Hawksbill", "Leatherback", "Green Sea Turtle")

HOME = Scene("home", topics=TOPICS)
QUIET = Scene("lesson", topics=TOPICS)
READING = Scene("lesson", reading="listening", topics=TOPICS)
PAUSED = Scene("lesson", reading="paused", topics=TOPICS)
FAILED = Scene("lesson", failed=True, topics=TOPICS)
OPEN = Scene(
    "quiz", question="Which is the largest species of sea turtle?", choices=TURTLES, question_open=True, topics=TOPICS
)
CONFIRMING = Scene("quiz", asked="submit", choices=TURTLES, question_open=True, topics=TOPICS)
MARKED = Scene("quiz", choices=TURTLES, topics=TOPICS)
SIGNING_OUT = Scene("progress", asked="sign_out", topics=TOPICS)


def test_every_frame_uses_known_commands_and_ideas() -> None:
    internal = {"RESUME", "OPEN_SUBJECT", "OPEN_CHAPTER", "SHOW_CHAPTERS", "READ_ONE"}
    assert {frame.command for frame in FRAMES} - internal <= BY_ID.keys()
    assert {idea for frame in FRAMES for idea in frame.ideas} <= IDEA_NAMES
    # Nothing is sent, and nobody is signed out, by a sentence with words that were not understood.
    assert {frame.command for frame in FRAMES if frame.exact} >= NEEDS_PLAIN_WORDS - {"CONFIRM"}
    assert all(frame.exact for frame in FRAMES if frame.command in NEEDS_PLAIN_WORDS)
    assert "CONFIRM" not in {frame.command for frame in FRAMES}


@pytest.mark.parametrize(
    ("scene", "spoken", "command"),
    [
        (HOME, "my teacher will ask about my marks tomorrow so can you show me how i have done", "SHOW_PROGRESS"),
        (HOME, "I was in the middle of a lesson yesterday and I would like to get back to it", "OPEN_LESSON"),
        (QUIET, "my eyes are paining so it would be nice if you read this lesson for me", "READ_LESSON"),
        (READING, "somebody is at the door so please stop reading for some time", "PAUSE_READING"),
        (READING, "I could not follow that because it was too fast", "SPEAK_SLOWER"),
        (READING, "you need not go this slow", "SPEAK_FASTER"),
        (READING, "I know this part already so we can leave it and move ahead", "SKIP_PARAGRAPH"),
        (PAUSED, "okay I am back now you can continue from where you stopped", "RESUME_READING"),
        (OPEN, "I am stuck here can you give me some small help", "HINT"),
        (OPEN, "I did not hear the second option because of the fan, say that one again", "READ_OPTION_B"),
        (MARKED, "I do not know why that was wrong can you show me the reason", "SHOW_EXPLANATION"),
        (FAILED, "the lesson is not coming at all, can you try to open it once more", "TRY_AGAIN"),
        (HOME, "I have finished everything for today, please log me out", "LOG_OUT"),
        (READING, "paws please", "PAUSE_READING"),
        (READING, "skip this, no, don't skip, say it again", "REPEAT"),
        (HOME, "log me out, no, not now, show my progress", "SHOW_PROGRESS"),
    ],
)
def test_a_longer_request_finds_its_command(scene: Scene, spoken: str, command: str) -> None:
    assert interpret(spoken, scene).command == command


@pytest.mark.parametrize(
    ("spoken", "place"),
    [
        ("we have a test on ratio and proportion next week so I want to go through that lesson", "maths chapter 3"),
        ("the one about plants looks interesting, can we see it", "science chapter 4"),
        ("open the first science chapter, I mean the second one", "science chapter 2"),
        ("the one before the animals chapter", "science chapter 4"),
        ("open chapter four of science", "science chapter 4"),
        ("open geography chapter one", "geography chapter 1"),
        ("go to science unit 2 and start where I left off", "science chapter 2"),
    ],
)
def test_a_chapter_is_found_by_its_topic_or_number(spoken: str, place: str) -> None:
    result = interpret(spoken, HOME)
    assert (result.command, result.request) == (None, place)


@pytest.mark.parametrize("spoken", ["not science, maths", "open science, no sorry, maths", "maths, not science"])
def test_the_refused_subject_is_not_opened(spoken: str) -> None:
    result = interpret(spoken, HOME)
    assert result.command == "OPEN_LESSON"
    assert "maths" in (result.request or "") and "science" not in (result.request or "")


@pytest.mark.parametrize(
    ("spoken", "option"),
    [
        ("after thinking for some time I feel the answer must be the hawksbill turtle", "B"),
        ("my grandfather told me about the leatherback so I will go with that one", "C"),
        ("don't choose C choose D", "D"),
        ("I want the second last not the second", "C"),
        ("answer is a miss", "A"),
        ("hawksbill is wrong so put olive ridley in its place", "A"),
    ],
)
def test_a_longer_answer_settles_on_one_option(spoken: str, option: str) -> None:
    assert interpret(spoken, OPEN).option == option


@pytest.mark.parametrize(
    "spoken",
    [
        "any option but B",
        "I choose A and D",
        "option B or D I said",
        "the sea turtle",  # Words of the question name no option.
        "which word should I say to choose option C",
        "my friend chose B",
        "before I send it I want to hear the third one",
        "mummy please bring me the green one",
        "is it B",
    ],
)
def test_naming_an_option_is_not_choosing_it(spoken: str) -> None:
    assert interpret(spoken, OPEN).option is None


@pytest.mark.parametrize("spoken", ["yes it is correct you can submit it", "yes I am sure, go ahead", "no wait, actually yes, send it"])
def test_a_clear_yes_confirms(spoken: str) -> None:
    assert interpret(spoken, CONFIRMING).command == "CONFIRM"


@pytest.mark.parametrize(
    "spoken",
    [
        "yes amma I am coming",
        "yes and after that the next question",
        "yes but I want to change it",
        "yes I think so maybe",
        "is it yes or no",
        "my teacher said yes",
        "submit is a funny word",
        "don't cancel it",
    ],
)
@pytest.mark.parametrize("scene", [CONFIRMING, SIGNING_OUT])
def test_nothing_else_confirms(spoken: str, scene: Scene) -> None:
    assert interpret(spoken, scene).command != "CONFIRM"


@pytest.mark.parametrize("spoken", ["not now I am still thinking", "let me check once more", "I am not sure", "no wait"])
def test_doubt_cancels(spoken: str) -> None:
    assert interpret(spoken, CONFIRMING).command == "CANCEL"


@pytest.mark.parametrize("scene", [HOME, QUIET, READING, PAUSED, OPEN, MARKED, FAILED])
@pytest.mark.parametrize(
    "spoken",
    [
        "um",
        "hmmm...",
        "",
        "we have a science quiz at school on friday",
        "my teacher said submit it",
        "my teacher said, open the next chapter",
        "mummy please bring me some water",
        "close the door please",
        "what is the difference between next idea and next chapter",
        "what happens if I say log out",
        "open the dinosaurs chapter",
        "I am not sure, submit my answer",
        "my brother wants to log out",
        "don't let it go to the next question",
        "I don't want to go home",
    ],
)
def test_these_do_nothing(scene: Scene, spoken: str) -> None:
    result = interpret(spoken, scene)
    assert (result.command, result.option) == (None, None)
    assert "chapter" not in (result.request or "")


def test_a_question_inside_a_sentence_is_found() -> None:
    result = interpret("I was wondering how plants make their food", QUIET)
    assert (result.intent, result.request) == ("question", "how plants make their food")


def test_the_same_words_depend_on_the_screen() -> None:
    assert interpret("can you say that again please I was not listening", READING).command in {"REPEAT", "REPEAT_POINT"}
    assert interpret("yes", HOME).command is None
    assert interpret("yes", CONFIRMING).command == "CONFIRM"
    assert interpret("the second one is what I want", HOME).option is None


def test_a_page_that_says_nothing_about_the_quiz_counts_as_open() -> None:
    assert scene_of({"active_quiz": True}).question_open
    assert not scene_of({"active_quiz": True, "question_open": False}).question_open
    assert not scene_of({"screen": "/concept/x"}).question_open


@pytest.mark.parametrize(
    "text",
    ["no, do not retry", "do not retry", "do not try again", "please do not load it again"],
)
def test_do_not_is_a_refusal_after_a_failed_load(text: str) -> None:
    assert interpret(text, Scene(screen="home", failed=True)).command is None


@pytest.mark.parametrize("text", ["do not select option B", "no option B", "not option B", "do not choose B", "anything except option B"])
def test_a_refused_option_is_neither_chosen_nor_read(text: str) -> None:
    heard = interpret(text, OPEN)
    assert heard.option is None and heard.command is None


def test_no_with_a_comma_still_corrects_the_choice() -> None:
    assert interpret("no, option C", OPEN).option == "C"


@pytest.mark.parametrize("text", ["open maths or english", "start the maths quiz or the english quiz", "open science or maths chapter 2"])
def test_two_subjects_with_or_open_neither(text: str) -> None:
    heard = interpret(text, HOME)
    assert heard.command is None and not re.search(r"chapter \d", heard.request or "")


@pytest.mark.parametrize("text", ["yes but wait", "yes, hold on"])
def test_yes_but_wait_leaves_the_question_open(text: str) -> None:
    assert interpret(text, CONFIRMING).command is None
