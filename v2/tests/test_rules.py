"""The rules that must hold whatever the language model says. No model is needed."""
import asyncio
import sqlite3

import numpy as np
import pytest

from server import pace, settings
from server.ears import Listener, Said
from server.hearing import doubt
from server.learner import KNOWN_AT_START, Store, by_subject, trace, update, weakest
from server.lessons import LessonError, load, parse
from server.mind import Meaning, said_plainly, spoken
from server.pin import Door, TooManyTries
from server.session import Session, SCROLL, is_echo, is_nod
from server.tutor import Tutor, words

LESSONS = load()


class FakeMind:
    def __init__(self, *meanings, replies=("A reply.",), raw=()):
        self.meanings, self.replies, self.raw = list(meanings), replies, list(raw)

    async def decide(self, heard, state):
        return self.meanings.pop(0)

    async def ask_json(self, *args, **kwargs):
        return self.raw.pop(0)

    async def speak(self, system, request):
        for reply in self.replies:
            yield reply


def tutor_with(*meanings, **fake):
    store = Store(":memory:")
    learner = store.add("Asha")
    tutor = Tutor(LESSONS, store, FakeMind(*meanings, **fake), learner)
    tutor.mode = "hello"
    return tutor


def say(tutor, text="x", clearness=None):
    async def collect():
        return [line.text async for line in tutor.hear(text, clearness)]
    return asyncio.run(collect())


def in_quiz(*meanings, **fake):
    tutor = tutor_with(Meaning("start_quiz"), *meanings, **fake)
    say(tutor)
    return tutor


# ---- lessons ----

def test_a_lesson_asked_for_by_name_opens_even_in_a_quiz():
    tutor = in_quiz()
    assert "Sea turtles" in say(tutor, "teach me about sea turtles")[0]
    assert tutor.mode == "lesson" and tutor.lesson["id"] == "english-sea-turtles"
    assert tutor._names_lesson("a turtle can learn the sea") is None


def test_every_lesson_is_complete_and_answers_are_spread_out():
    questions = [question for lesson in LESSONS.values() for question in lesson["quiz"]]
    assert len(LESSONS) == 36 and len(questions) == 122
    assert sum(lesson["draft"] for lesson in LESSONS.values()) == 12
    assert all(len(set(question["choices"])) == 3 for question in questions)
    places = [question["correct"] for question in questions]
    assert min(places.count(place) for place in range(3)) >= 20


def test_a_lesson_with_a_missing_hint_is_refused_with_its_name():
    text = "# x | X\n= solid | a\nText.\n? Ask?\nQ One?\n+ a\n- b\n- c\n! because"
    with pytest.raises(LessonError, match="One?"):
        parse(text, "science")


# ---- marking ----

def test_a_wrong_answer_gets_a_hint_and_a_second_try_and_only_the_first_try_counts():
    tutor = in_quiz()
    question = tutor.question
    wrong = (question["correct"] + 1) % 3
    tutor.mind.meanings = [Meaning("choose", wrong), Meaning("choose", question["correct"])]
    first = say(tutor)
    assert question["hint"] in first and question["because"] not in first and tutor.question is question
    assert question["because"] in say(tutor)
    assert [row["right"] for row in tutor.store.evidence(tutor.learner_id)] == [False]
    assert tutor.at == 1


def test_two_wrong_answers_explain_and_move_on():
    tutor = in_quiz()
    question = tutor.question
    tutor.mind.meanings = [Meaning("choose", (question["correct"] + n) % 3) for n in (1, 2)]
    say(tutor)
    assert any("The answer is" in line for line in say(tutor)) and tutor.at == 1


def test_an_unsure_answer_is_not_marked_until_it_is_confirmed():
    tutor = in_quiz(Meaning("unsure_choice", 0))
    say(tutor)
    assert tutor.pending == 0 and tutor.store.evidence(tutor.learner_id) == [] and tutor.at == 0


def test_greeting_during_a_question_changes_nothing():
    tutor = in_quiz(Meaning("talk"))
    before = tutor.question
    say(tutor, "hello")
    assert tutor.question is before and tutor.store.evidence(tutor.learner_id) == []


def test_the_model_cannot_give_the_answer_away():
    tutor = in_quiz(Meaning("talk"))
    answer = tutor.question["choices"][tutor.question["correct"]]
    tutor.mind.replies = (f"It is {answer}, of course.",)
    said = say(tutor, "what is it")
    assert not any(answer.lower() in line.lower() for line in said)
    assert tutor.question["hint"] in said[0]


def test_hints_never_remove_the_right_answer():
    tutor = in_quiz(Meaning("hint"), Meaning("hint"))
    say(tutor)
    second = say(tutor)[0]
    right = tutor.question["choices"][tutor.question["correct"]]
    assert right in second.split("So is it")[1]


def test_a_finished_quiz_ends_and_can_be_restarted_with_wrong_questions_first():
    tutor = in_quiz()
    missed = tutor.question["id"]
    tutor.mind.meanings = [Meaning("choose", (tutor.question["correct"] + n) % 3) for n in (1, 2)]
    say(tutor), say(tutor)
    while tutor.mode == "quiz":
        tutor.mind.meanings = [Meaning("choose", tutor.question["correct"])]
        say(tutor)
    assert tutor.mode == "done" and tutor.right_first_time == 4
    tutor.mind.meanings = [Meaning("start_quiz")]
    say(tutor)
    assert tutor.question["id"] == missed


# ---- lesson flow ----

def test_a_lesson_runs_to_the_end_and_remembers_the_place():
    tutor = tutor_with(*[Meaning("next")] * 6)
    say(tutor, "yes")
    assert tutor.mode == "lesson" and tutor.part == 0
    say(tutor, "ok")
    assert tutor.store.learner(tutor.learner_id)["part"] == 1
    for _ in range(4):
        say(tutor, "ok")
    assert tutor.mode == "done"


def test_repeating_after_a_simpler_explanation_repeats_that_explanation():
    tutor = tutor_with(Meaning("next"), Meaning("simpler"), Meaning("repeat"), replies=("Think of rice.",))
    say(tutor, "yes")
    assert "Think of rice." in say(tutor)
    assert "Think of rice." in say(tutor)


def test_teaching_back_credits_only_ideas_that_were_spoken_about():
    # The model says yes to everything. Only the parts whose words were used may count.
    judged = [{"doing": "explaining"}, *[{"verdict": "true"}] * 5]
    tutor = tutor_with(Meaning("teach_back"), raw=judged)
    say(tutor)
    said = say(tutor, "a liquid flows and slides and takes the shape of its container, and a gas flies freely and fills a balloon")
    assert tutor.told == {2, 3} and any("what matter is" in line for line in said)
    tutor.mind.raw = [{"doing": "finished"}]
    say(tutor, "that is all")
    evidence = tutor.store.evidence(tutor.learner_id)
    assert evidence[0]["kind"] == "teach_back" and not evidence[0]["right"] and evidence[0]["given"] == "2 of 5 ideas"


def test_a_topic_word_finds_its_lesson_without_the_model():
    tutor = tutor_with(Meaning("change_lesson"))
    say(tutor, "tell me about camels")
    assert tutor.lesson["id"] == "science-world-of-animals" and tutor.mode == "lesson"


def test_a_name_is_confirmed_before_a_learner_is_created():
    store = Store(":memory:")
    tutor = Tutor(LESSONS, store, FakeMind(raw=[{"agrees": "neither", "name": "Meera"}, {"agrees": "yes", "name": ""}]))
    assert say(tutor, "I'm Meera") == ["Did you say Meera?"] and store.learners() == []
    say(tutor, "yes")
    assert store.learners()[0]["name"] == "Meera" and tutor.mode == "hello"


def test_an_invented_name_is_ignored():
    tutor = Tutor(LESSONS, Store(":memory:"), FakeMind(raw=[{"agrees": "neither", "name": "Ravi"}]))
    assert "What name" in say(tutor, "hello")[0]


# ---- estimating what is known ----

def test_right_answers_raise_and_wrong_answers_lower_the_estimate():
    assert update(0.5, True, "answer") > 0.5 > update(0.5, False, "answer")
    assert update(0.5, True, "answer") > update(0.5, True, "answer_after_hint")


def test_the_update_matches_a_hand_calculation():
    # P(known | right) = .3*.9 / (.3*.9 + .7/3) = .27/.50333 = .53642; then + (1-.53642)*.12
    assert update(KNOWN_AT_START, True, "answer") == pytest.approx(0.59205, abs=1e-4)


def test_the_weakest_subject_is_named_only_with_enough_answers():
    maths = [("maths-numbers", False, "answer")] * 3
    assert weakest(by_subject(trace(maths), LESSONS)) is None
    rows = maths + [("maths-algebra", False, "answer")] + [("science-matter-basics", True, "answer")] * 5
    assert weakest(by_subject(trace(rows), LESSONS)).subject == "mathematics"
    assert weakest(by_subject(trace(rows[4:]), LESSONS)) is None


def test_deleting_a_learner_deletes_their_answers():
    store = Store(":memory:")
    learner = store.add("Asha")
    store.record(learner, "maths-numbers", True, "answer")
    assert store.remove(learner) and store.evidence(learner) == [] and not store.remove(learner)


# ---- understanding choices without the model ----

@pytest.mark.parametrize(("heard", "expected"), [
    ("Option B.", 1), ("see", 2), ("Um, the first one", 0), ("the last one", 2), ("its colour", 0), ("container", 2), ("con con container", 2),
    ("no, the container one", 2), ("not the container", None), ("wait no I mean the shadow", 1), ("something to pour into", None), ("colour or shadow", None), ("a", 0),
])
def test_plain_choices(heard, expected):
    assert said_plainly(heard, ["Colour", "Shadow", "Container"]) == expected


def test_shared_words_do_not_pick_a_choice():
    choices = ["The Tibetan Plateau", "The Deccan Plateau", "The Colorado Plateau"]
    assert said_plainly("the plateau", choices) is None and said_plainly("deccan", choices) == 1
    assert said_plainly("it has no mass", ["It has a fixed shape", "It has no mass", "Its particles spread out"]) == 1


# ---- listening ----

class Detector:
    def reset(self): pass
    def __call__(self, window): return float(window.max())


def feed(listener, *spans):
    events = []
    for level, seconds in spans:
        events += [event.kind for event in listener.feed(np.full(int(seconds * 16000), level, np.float32))]
    return events


def test_a_pause_inside_a_sentence_does_not_end_it():
    listener = Listener(Detector())
    assert feed(listener, (0, .5), (1, 1), (0, 1.0), (1, 1)) == ["started", "paused", "resumed"]
    assert feed(listener, (0, 1.6)) == ["paused", "finished"]


def test_a_click_is_not_speech_and_the_tutors_own_voice_needs_more_evidence():
    assert feed(Listener(Detector()), (1, .06), (0, 2)) == []
    guarded = Listener(Detector())
    guarded.guarded = True
    assert feed(guarded, (1, .16), (0, 2)) == []
    assert "started" in feed(guarded, (1, .4))


def test_the_detector_is_refreshed_in_a_long_silence_but_not_during_speech():
    class Counting(Detector):
        resets = -1
        def reset(self): self.resets += 1
    detector = Counting()
    listener = Listener(detector)
    feed(listener, (0, 7))
    assert detector.resets == 3
    feed(listener, (1, 5))
    assert detector.resets == 3


def test_echo_and_nods():
    tutor = "In a liquid, the particles can slide past each other."
    assert is_echo("the particles can slide past each other", tutor)
    assert not is_echo("wait what is a particle please", tutor) and not is_echo("liquid", tutor)
    assert is_nod("Mm-hmm, okay.") and not is_nod("stop") and not is_nod("")
    assert is_nod("yes", "Air is a gas.") and not is_nod("yes", "Shall we carry on?")


def test_nothing_unspeakable_reaches_the_voice():
    assert spoken('**Hi** “there” 😀 {x}') == "Hi there x"


# ---- revision ----

def test_questions_come_back_later_each_time_they_are_right():
    from datetime import date
    from server.revision import choose, due_now, schedule

    def row(question, right, day, kind="answer"):
        return {"question": question, "right": right, "kind": kind, "at": f"2026-01-{day:02}T12:00:00+00:00"}
    rows = [row("a", True, 1), row("a", True, 3), row("b", True, 3), row("b", False, 5), row("", True, 5, "teach_back"), row("gone", False, 1)]
    due = schedule(rows)
    assert due["a"] == date(2026, 1, 7) and due["b"] == date(2026, 1, 6) and "" not in due
    assert due_now(rows, {"a", "b"}, date(2026, 1, 6)) == ["b"]
    assert due_now(rows, {"a", "b"}, date(2026, 1, 5)) == []
    assert choose(rows, {"a", "b"}) == ["b", "a"]


def test_revision_visits_other_lessons_and_comes_back():
    other = LESSONS["english-sea-turtles"]
    tutor = tutor_with(Meaning("revise"), Meaning("choose", other["quiz"][0]["correct"]))
    first = tutor.lesson
    tutor.store.record(tutor.learner_id, other["id"], False, "answer", other["quiz"][0]["id"], "x")
    say(tutor)
    assert tutor.mode == "quiz" and tutor.lesson is other and tutor.view()["question"]["revising"]
    say(tutor)
    assert tutor.lesson is first and tutor.mode == "hello" and tutor.home is None
    assert tutor.store.evidence(tutor.learner_id)[-1]["lesson_id"] == other["id"]


def test_a_returning_learner_is_offered_what_is_due_and_yes_starts_it():
    for reply, mode in (("yes please", "quiz"), ("no, the lesson", "lesson")):
        tutor = tutor_with(Meaning("next"))
        lesson = LESSONS["english-sea-turtles"]
        tutor.store.remember_place(tutor.learner_id, lesson["id"], 1)
        tutor.store.record(tutor.learner_id, lesson["id"], False, "answer", lesson["quiz"][0]["id"], "x")
        tutor.store._run("UPDATE evidence SET at = '2026-01-01T00:00:00+00:00'")

        async def begin():
            return [line.text async for line in tutor.start()]
        assert "ready to try again" in asyncio.run(begin())[-1]
        say(tutor, reply)
        assert tutor.mode == mode


def test_revision_with_nothing_to_revise_says_so():
    tutor = tutor_with(Meaning("revise"))
    assert "nothing to revise" in say(tutor)[0] and tutor.mode == "hello"


def test_the_map_shows_every_lesson():
    tutor = tutor_with(Meaning("change_lesson"), Meaning("talk"))
    lessons = [lesson for subject in tutor.map() for lesson in subject["lessons"]]
    assert len(lessons) == len(LESSONS) and sum(lesson["here"] for lesson in lessons) == 1
    tutor.mode = "choosing"
    assert "map" in tutor.view()


# ---- settings ----

def test_settings_can_be_asked_for_in_many_ways():
    from server.settings import DEFAULTS, asked
    for text, change in {"can you speak slower please": {"speed": .8}, "you're talking too fast": {"speed": .8}, "slow down": {"speed": .8}, "speak a bit faster": {"speed": 1.1},
                         "you talk too slowly": {"speed": 1.1}, "make the text bigger": {"text": "large"}, "the letters are too small": {"text": "large"}, "the text is too big, make it smaller": {"text": "normal"},
                         "stop the background moving": {"motion": "calm"}, "can I have a different voice": {"voice": "am_michael"}}.items():
        assert asked(text, DEFAULTS)[0] == change, text


def test_talk_about_the_lesson_does_not_change_settings():
    from server.settings import DEFAULTS, asked
    for text in ("a snail is slow", "light is faster than sound", "why do people speak slowly", "I like reading fast", "small letters come after the capital letter", "liquids move and waves start", "the screen is a solid", "big elephants", "he has a new voice"):
        assert asked(text, DEFAULTS) is None, text


def test_settings_are_kept_for_each_learner():
    store = Store(":memory:")
    one, two = store.add("Asha"), store.add("Ravi")
    store.set(one, "speed", .8)
    assert store.settings(one) == {"speed": .8} and store.settings(two) == {}


# ---- lesson maker ----

DRAFT = {"parts": [{"name": "Roots", "teach": "Roots hold the plant. They drink water", "ask": "Have you seen a root", "emoji": "🌱"}, {"name": "Leaves", "teach": "Leaves make food.", "ask": "What leaf do you like?", "emoji": "x|y"}],
         "quiz": [{"question": "What drinks water?", "right": "Roots", "wrong": "Flowers", "also_wrong": "Seeds", "hint": "They are roots.", "because": "Roots drink water."},
                  {"question": "What makes food?", "right": "Leaves", "wrong": "Roots", "also_wrong": "99 stones", "hint": "It is green.", "because": "Leaves make food."},
                  {"question": "How many?", "right": "42 petals", "wrong": "One", "also_wrong": "Two", "hint": "Many.", "because": "There are many."}]}


def test_a_draft_becomes_a_lesson_and_doubts_are_named(tmp_path):
    from server.maker import OwnLessons, draft

    class Writer:
        async def ask_json(self, *_, **__):
            return DRAFT
    text, doubts = asyncio.run(draft(Writer(), "Plants | at home", "Roots hold the plant and drink water. Leaves make food for the plant. Flowers have petals."))
    lessons = dict(LESSONS)
    own = OwnLessons(tmp_path, lessons)
    lesson = own.save("science", text)
    assert lesson["parts"][0]["scene"] == "pic:🌱" and lesson["parts"][1]["scene"] == "mixed" and lesson["id"] in lessons
    assert any("42 petals" in doubt for doubt in doubts) and any("gives the answer away" in doubt for doubt in doubts)
    again = dict(LESSONS)
    assert OwnLessons(tmp_path, again).listed()[0]["id"] == lesson["id"] and own.remove(lesson["id"]) and lesson["id"] not in lessons


def test_own_lessons_cannot_replace_built_in_ones_or_leave_their_folder(tmp_path):
    from server.lessons import LessonError
    from server.maker import OwnLessons
    import pytest
    own = OwnLessons(tmp_path, dict(LESSONS))
    body = "= mixed | a\nText.\n? Why?\nQ One?\n+ a\n- b\n- c\n~ h\n! e\n"
    for first in ("# science-matter | X", "# own-../../x | X", "# ../own-x | X"):
        with pytest.raises(LessonError):
            own.save("science", f"{first}\n{body}")
    own.save("science", f"# own-x | X\n{body}")
    with pytest.raises(FileExistsError):
        own.save("science", f"# own-x | X\n{body}")
    (tmp_path / "science--own-bad.txt").write_text("nonsense", "utf8")
    assert len(OwnLessons(tmp_path, dict(LESSONS)).broken) == 1


# ---- carried over from the first app ----

def test_the_wait_follows_the_learners_own_pauses():
    assert pace.pace([]) == pace.USUAL
    assert pace.pace([2.0]) == pace.USUAL  # one odd pause changes nothing
    assert pace.pace([0.2, 1.6, 2.0]) == 2.0
    assert pace.pace([9, 9]) == pace.MOST
    assert pace.pace([], more_time=True) == pace.LONG
    assert len(pace.learn([1.0] * 10, 2.0)) == 10


@pytest.mark.parametrize("text, more", [
    ("It's because", True), ("yes. No, wait", True), ("um", True), ("the particles and...", True), ("I think it's,", True),
    ("A", False), ("solid", False), ("Because the particles spread out.", False), ("what is that?", False),
])
def test_unfinished_words_get_more_time(text, more):
    assert pace.unfinished(text) is more


@pytest.mark.parametrize("text, time", [
    ("give me more time", "long"), ("I need some extra time to think", "long"), ("you keep cutting me off", "long"), ("can you wait a bit longer", "long"),
    ("don't wait so long", "normal"),
    ("heating gives the water more time", None), ("it takes a longer time to boil", None), ("I want to spend more time on plants", None),
])
def test_more_time_is_asked_for_in_ordinary_words(text, time):
    found = settings.asked(text, settings.DEFAULTS)
    assert (found[0]["time"] if found else None) == time


@pytest.mark.parametrize("text, to", [
    ("scroll down", "down"), ("please scroll up a bit", "up"), ("go to the top", "top"), ("take me back to the bottom of the page", "bottom"),
    ("the ball will go down", None), ("water goes up", None), ("go on", None),
])
def test_scrolling_by_voice(text, to):
    found = SCROLL.match(" ".join(words(text)))
    assert (found and (found["end"] or found["way"])) == to


def test_a_pause_inside_a_sentence_is_measured():
    chances = iter([.9] * 20 + [0] * 25 + [.9] * 20 + [0] * 60)
    detector = Detector()
    detector.__class__ = type("Scripted", (Detector,), {"__call__": lambda self, window: next(chances)})
    events = Listener(detector, pause=1.3).feed(np.zeros(512 * 125, np.float32))
    assert [event.kind for event in events] == ["started", "paused", "resumed", "paused", "finished"]
    assert events[-1].longest_pause == pytest.approx(25 * .032)


def test_pin_locks_after_wrong_tries_and_opens_with_the_right_one():
    now = [1000.0]
    store = Store(":memory:")
    door = Door(store, clock=lambda: now[0])
    assert door.is_open(None)
    with pytest.raises(ValueError):
        door.choose("12a4")
    key = door.choose("4826")
    assert door.is_open(key) and not door.is_open(None) and not door.is_open("made up")
    assert "4826" not in str(store.kept("pin"))
    for _ in range(5):
        assert door.unlock("0000") is None
    with pytest.raises(TooManyTries):
        door.unlock("4826")
    with pytest.raises(TooManyTries):
        Door(store, clock=lambda: now[0]).unlock("4826")  # a restart does not help
    now[0] += 31
    assert door.is_open(door.unlock("4826"))
    now[0] += 31 * 60
    assert not door.is_open(key)
    door.remove()
    assert door.is_open(None)


def test_a_misheard_answer_does_not_count():
    tutor = in_quiz()
    store, mind = tutor.store, tutor.mind
    wrong = (tutor.question["correct"] + 1) % 3
    right = tutor.question["correct"]
    mind.meanings = [Meaning("choose", wrong)]
    say(tutor, "that one")
    assert [row["right"] for row in store.evidence(tutor.learner_id)] == [False]
    mind.meanings = [Meaning("choose", right)]
    assert "misheard" in " ".join(say(tutor, f"no, I said {tutor.question['choices'][right]}"))
    assert store.evidence(tutor.learner_id) == [] and tutor.pending == right
    mind.meanings = [Meaning("choose", right)]
    question = tutor.question["id"]
    say(tutor, "yes")
    rows = store.evidence(tutor.learner_id)
    assert [(row["right"], row["kind"], row["question"]) for row in rows] == [(True, "answer_after_hint", question)]


def test_wait_does_not_confirm_an_answer():
    tutor = in_quiz()
    store, mind = tutor.store, tutor.mind
    mind.meanings = [Meaning("unsure_choice", 0)]
    say(tutor, "maybe that one")
    assert tutor.pending == 0
    assert say(tutor, "Yes. No, wait.") == ["Take your time."]
    assert tutor.pending is None and store.evidence(tutor.learner_id) == []


def test_drafts_are_named_as_drafts_and_never_suggested():
    tutor = in_quiz()
    store = tutor.store
    for lesson in LESSONS.values():
        if not lesson["draft"]:
            store.record(tutor.learner_id, lesson["id"], True, "answer")
    assert not LESSONS[tutor._suggest()]["draft"]
    draft = next(lesson for lesson in LESSONS.values() if lesson["draft"])

    async def opened():
        return " ".join([line.text async for line in tutor.open(draft["id"])])
    assert "has not checked" in asyncio.run(opened())


def test_the_rest_of_an_unfinished_sentence_is_joined_and_the_pause_is_learned():
    class Socket:
        sent = []
        async def send_text(self, text): self.sent.append(text)
        async def send_bytes(self, data): pass

    class Transcriber:
        texts = [Said("It is because", -0.9), Said("the particles spread out", -0.1)]
        def write_down(self, audio, topic=""): return self.texts.pop(0)

    async def talk():
        tutor = tutor_with()
        session = Session(Socket(), tutor, Detector(), Transcriber(), None)
        heard = []

        async def respond(text, clearness): heard.append((text, clearness))
        session._respond = respond
        sound = lambda level, seconds: np.full(int(seconds * 16000), level * 32000, "<i2").tobytes()
        await session._audio(sound(1, 1) + sound(0, 1.5))
        await asyncio.sleep(0.4)
        assert heard == []  # still waiting for the rest
        await session._audio(sound(1, 1) + sound(0, 1.5))
        await asyncio.wait([session._turn])
        return heard, session._pauses
    heard, pauses = asyncio.run(talk())
    assert heard == [("It is because the particles spread out", -0.9)]
    assert len(pauses) == 1 and pauses[0] > pace.USUAL


# ---- answers that may have been misheard ----

def test_an_answer_that_was_surely_heard_counts_as_before():
    for known in (0.05, 0.3, 0.8):
        assert update(known, True, "answer", 0.0) == pytest.approx(update(known, True, "answer"))
        assert update(known, False, "answer", 1e-9) == pytest.approx(update(known, False, "answer"), abs=1e-6)


@pytest.mark.parametrize("right", [True, False])
def test_the_more_doubt_the_less_an_answer_moves_the_estimate(right):
    learned = lambda known: known + (1 - known) * 0.12  # what practice alone does
    moves = [abs(update(0.5, right, "answer", doubt) - learned(0.5)) for doubt in (0, 0.1, 0.3, 0.5, 2 / 3)]
    assert moves == sorted(moves, reverse=True) and moves[-1] == pytest.approx(0)
    assert update(0.5, right, "answer", 5.0) == pytest.approx(learned(0.5))  # never turned around by a bad number


def test_doubt_matches_counting_every_case_by_hand():
    guess, slip, doubt, known = 1 / 3, 0.10, 0.3, 0.4
    # Marked wrong: they knew it and it was misheard, or slipped and it was not heard as the right one.
    knew = known * ((1 - slip) * doubt + slip * (1 - doubt / 2))
    not_known = (1 - known) * (guess * doubt + (1 - guess) * (1 - doubt / 2))
    seen = knew / (knew + not_known)
    assert update(known, False, "answer", doubt) == pytest.approx(seen + (1 - seen) * 0.12)


def test_unclear_wrong_answers_do_not_make_a_topic_weak():
    clear = [("english-sea-turtles", False, "answer", 0.02)] * 3
    unclear = [("english-sea-turtles", False, "answer", 0.5)] * 3
    assert trace(clear)["english-sea-turtles"].level == "needs practice"
    assert trace(unclear)["english-sea-turtles"].level == "not heard clearly enough yet"
    # Enough of them still add up, so a real weakness is not hidden for ever.
    assert trace(unclear * 4)["english-sea-turtles"].level == "needs practice"


def test_an_unclear_answer_is_checked_once_before_it_is_marked():
    tutor = in_quiz()
    wrong, unclear = (tutor.question["correct"] + 1) % 3, -1.2
    tutor.mind.meanings = [Meaning("choose", wrong)]
    assert "Is that your answer" in say(tutor, "mumble", unclear)[0]
    assert tutor.store.evidence(tutor.learner_id) == []
    tutor.mind.meanings = [Meaning("choose", wrong)]
    say(tutor, "yes", unclear)
    row, = tutor.store.evidence(tutor.learner_id)
    assert not row["right"] and 0 < row["doubt"] < doubt(unclear)


def test_someone_who_is_never_clear_is_not_asked_for_ever():
    tutor = in_quiz()
    right, unclear = tutor.question["correct"], -1.2
    tutor.mind.meanings = [Meaning("choose", (right + 1) % 3), Meaning("choose", right)]
    say(tutor, "mumble", unclear)
    say(tutor, "no, the other one", unclear)
    row, = tutor.store.evidence(tutor.learner_id)
    assert row["right"] and row["doubt"] == pytest.approx(doubt(unclear), abs=0.001)


def test_clear_and_typed_answers_are_marked_at_once():
    for clearness in (None, -0.1):
        tutor = in_quiz(Meaning("choose", 0))
        say(tutor, "the first one", clearness)
        assert len(tutor.store.evidence(tutor.learner_id)) == 1


def test_an_older_database_gains_the_doubt_column_and_keeps_its_answers(tmp_path):
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.executescript("""
        CREATE TABLE learner (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE COLLATE NOCASE, lesson_id TEXT, part INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL);
        CREATE TABLE evidence (id INTEGER PRIMARY KEY, learner_id INTEGER NOT NULL REFERENCES learner(id) ON DELETE CASCADE,
            lesson_id TEXT NOT NULL, question TEXT, given TEXT, right INTEGER NOT NULL, kind TEXT NOT NULL, at TEXT NOT NULL);
        INSERT INTO learner VALUES (1, 'Asha', NULL, 0, '2026-12-27');
        INSERT INTO evidence VALUES (1, 1, 'english-sea-turtles', 'q', 'Sand', 0, 'answer', '2026-12-27T08:00:00+00:00');
    """)
    old.commit()
    old.close()
    for _ in range(2):  # opening it again must not fail either
        store = Store(path)
        assert [(row["given"], row["doubt"]) for row in store.evidence(1)] == [("Sand", 0)]
        store._db.close()
