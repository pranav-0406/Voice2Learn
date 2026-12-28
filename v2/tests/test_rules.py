"""The rules that must hold whatever the language model says. No model is needed."""
import asyncio

import numpy as np
import pytest

from server import pace, settings
from server.ears import Listener
from server.learner import KNOWN_AT_START, Store, by_subject, trace, update, weakest
from server.lessons import LessonError, load, parse
from server.mind import Meaning, MindUnavailable, said_plainly, spoken
from server.logins import Logins, TooManyTries
from server.main import PORT, create_app
from server.session import Session, SCROLL, is_echo, is_nod
from server.tutor import Tutor, words
from server import safety

LESSONS = load()


class FakeMind:
    def __init__(self, *meanings, replies=("A reply.",), raw=()):
        self.meanings, self.replies, self.raw = list(meanings), replies, list(raw)

    async def decide(self, heard, state):
        return self.meanings.pop(0)

    async def concern(self, heard):
        return safety.concern(heard)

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


def say(tutor, text="x"):
    async def collect():
        return [line.text async for line in tutor.hear(text)]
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

def submit(tutor, text="x"):
    before = tutor.store.evidence(tutor.learner_id)
    say(tutor, text)
    assert tutor.pending is not None and not tutor.confirming
    say(tutor, "submit answer")
    assert tutor.confirming and tutor.store.evidence(tutor.learner_id) == before
    return say(tutor, "yes")


@pytest.mark.parametrize("spoken,subject", [
    ("science", "science"), ("math", "mathematics"), ("English", "english"), ("social science", "social_science")])
def test_guided_quiz_by_subject_with_no_model_or_saved_guest(spoken, subject):
    store = Store(":memory:")
    tutor = Tutor(LESSONS, store, FakeMind())
    assert "Hello" in say(tutor, "Hello!")[0]
    assert "Which subject" in say(tutor, "Um, open quiz please")[0]
    assert len(tutor.view()["subjects"]) == 4
    say(tutor, "not science")
    assert tutor.mode == "subject"
    say(tutor, spoken)
    assert tutor.view()["practice"] and tutor.view()["learner_id"] is None
    assert tutor.mode == "quiz" and len(tutor.questions) == 3
    for q in tutor.questions:
        assert tutor.question is q and tutor.lesson["subject"] == subject and not tutor.lesson.get("draft")
        say(tutor, "Option B")
        assert tutor.pending == 1 and not tutor.confirming
        say(tutor, "yes")
        assert tutor.pending == 1 and tutor.question is q
        say(tutor, "submit answer")
        say(tutor, "change it to C")
        assert tutor.pending == 2 and not tutor.confirming
        say(tutor, "cancel")
        assert tutor.pending is None and tutor.question is q
        submit(tutor, "option " + "ABC"[q["correct"]])
    assert tutor.mode == "done" and tutor.right_first_time == 3
    rows = tutor.store.evidence(tutor.learner_id)
    assert [r["lesson_id"] for r in rows] == [q["id"].split("/")[0] for q in tutor.questions]
    assert store.learners() == []


@pytest.mark.parametrize("interrupt", ["yes, no wait", "yesterday", "no", "cancel",
                                       "repeat", "hint", "hello", "option C", "not option C", "option A or option B",
                                       "I never said yes", "my father hits me", "can you explain it?"])
def test_no_stale_confirmation(interrupt):
    tutor = in_quiz(Meaning("talk"))
    say(tutor, "option B")
    say(tutor, "submit answer")
    assert tutor.confirming
    say(tutor, interrupt)
    assert not tutor.confirming
    say(tutor, "yes")
    assert tutor.at == 0 and tutor.store.evidence(tutor.learner_id) == []


def quiz_with(*turns):
    tutor = in_quiz()
    for turn in turns:
        said = say(tutor, turn)
    return tutor, " ".join(said)


@pytest.mark.parametrize("said, option", [
    ("Option B, no, I meant A", 0), ("not B, C", 2), ("Option A, no, B.", 1), ("liquid, no, I mean solid", 1), ("just A", 0), ("wait, A", 0), ("See.", 2),
    ("actually, option A", 0), ("change it to C", 2), ("no, I said A", 0), ("I don't want B, I want C", 2), ("B, sorry, C", 2), ("um the second one", 1), ("Bee", 1), ("option A, wait, no, option C please", 2)])
def test_the_choice_they_settled_on_is_held_and_read_out(said, option):
    tutor, reply = quiz_with("option B", said)
    assert tutor.pending == option and tutor.question["choices"][option] in reply
    assert not tutor.confirming and tutor.store.evidence(tutor.learner_id) == []


def test_refusing_the_held_choice_lets_it_go():
    assert quiz_with("option B", "not option B")[0].pending is None
    assert quiz_with("option B", "not option C")[0].pending == 1


def test_a_short_wait_keeps_the_choice():
    tutor, _ = quiz_with("option B", "hang on")
    assert tutor.pending == 1


@pytest.mark.parametrize("turns", [
    ("option B", "yes"), ("submit answer", "yes"), ("option B", "submit answer", "don't submit", "yes"), ("option B", "submit answer", "okay"), ("option B", "submit answer", "yes?"),
    ("option B", "submit answer", "option A", "yes"), ("option B", "submit answer", "hang on", "yes"), ("submit option B",), ("yes",), ("option B", "submit answer", "submit answer")])
def test_nothing_is_saved_without_a_read_back_and_then_a_yes(turns):
    tutor, _ = quiz_with(*turns)
    assert tutor.store.evidence(tutor.learner_id) == [] and tutor.at == 0


@pytest.mark.parametrize("yes", ["yes", "Yeah.", "Yes, please.", "Yes. Yes.", "yep"])
def test_a_clear_yes_after_the_read_back_saves_once(yes):
    tutor, _ = quiz_with("option B", "submit answer", yes)
    assert len(tutor.store.evidence(tutor.learner_id)) == 1


def test_the_read_back_names_the_choice_and_never_says_yes():
    _, reply = quiz_with("option B", "submit answer")
    assert "B, " in reply and "yes" not in words(reply)


def test_a_correction_after_saving_does_not_answer_the_next_question():
    tutor = in_quiz()
    submit(tutor, "option " + "ABC"[tutor.question["correct"]])
    saved = tutor.store.evidence(tutor.learner_id)
    reply = " ".join(say(tutor, "no, I meant A"))
    assert "already saved" in reply and tutor.question["prompt"] in reply
    assert tutor.at == 1 and tutor.pending is None and tutor.store.evidence(tutor.learner_id) == saved


def test_an_interruption_during_the_explanation_starts_the_next_question():
    tutor = in_quiz()
    say(tutor, "option " + "ABC"[tutor.question["correct"]]); say(tutor, "submit answer")

    async def cut_off():
        async for _ in tutor.hear("yes"):
            break  # the learner speaks over the first sentence
    asyncio.run(cut_off())
    assert tutor.graded and tutor.view()["question"]["graded"]
    say(tutor, "option A")
    assert tutor.at == 1 and tutor.pending == 0 and len(tutor.store.evidence(tutor.learner_id)) == 1


def test_a_stopped_model_does_not_lose_the_saved_answer():
    tutor = in_quiz()
    wrong = next(i for i in range(3) if i != tutor.question["correct"])
    submit(tutor, "option " + "ABC"[wrong])

    async def gone(*args):
        raise MindUnavailable("stopped")
    tutor.mind.decide = gone
    with pytest.raises(MindUnavailable):
        say(tutor, "you misheard me completely")
    assert len(tutor.store.evidence(tutor.learner_id)) == 1 and tutor.tried == [wrong]


@pytest.mark.parametrize("said, subject", [("I want science please", "science"), ("let's do maths", "mathematics"), ("maths, no, English", "english"), ("the social science one", "social_science")])
def test_a_subject_can_be_named_in_a_sentence(said, subject):
    tutor = tutor_with()
    say(tutor, "open quiz"); say(tutor, said)
    assert tutor.mode == "quiz" and tutor.lesson["subject"] == subject


def test_a_name_that_is_refused_is_not_chosen():
    store = Store(":memory:")
    asha, ravi = store.add("Asha"), store.add("Ravi")
    tutor = Tutor(LESSONS, store, FakeMind(raw=[{"agrees": "no", "name": "Asha"}]))
    tutor.mode = "who"
    assert "What name" in say(tutor, "I'm not Asha")[-1] and tutor.learner_id is None
    say(tutor, "I'm not Asha, I'm Ravi")
    assert tutor.learner_id == ravi


def test_confirmed_choice_counts_only_once_even_if_the_model_wants_to_grade():
    tutor = in_quiz(Meaning("choose", 1))
    say(tutor, "that one")
    assert tutor.pending == 1
    say(tutor, "yes")
    assert not tutor.store.evidence(tutor.learner_id)
    assert tutor.question["choices"][1] in say(tutor, "submit answer")[0]
    say(tutor, "Yes.")
    say(tutor, "yes")
    assert len(tutor.store.evidence(tutor.learner_id)) == 1


def test_a_wrong_answer_gets_a_hint_and_a_second_try_and_only_the_first_try_counts():
    tutor = in_quiz()
    question = tutor.question
    wrong = (question["correct"] + 1) % 3
    tutor.mind.meanings = [Meaning("choose", wrong), Meaning("choose", question["correct"])]
    first = submit(tutor)
    assert question["hint"] in first and question["because"] not in first and tutor.question is question
    assert question["because"] in submit(tutor)
    assert [row["right"] for row in tutor.store.evidence(tutor.learner_id)] == [False]
    assert tutor.at == 1


def test_two_wrong_answers_explain_and_move_on():
    tutor = in_quiz()
    question = tutor.question
    tutor.mind.meanings = [Meaning("choose", (question["correct"] + n) % 3) for n in (1, 2)]
    submit(tutor)
    assert any("The answer is" in line for line in submit(tutor)) and tutor.at == 1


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
    submit(tutor), submit(tutor)
    while tutor.mode == "quiz":
        tutor.mind.meanings = [Meaning("choose", tutor.question["correct"])]
        submit(tutor)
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
    submit(tutor)
    assert tutor.lesson is first and tutor.mode == "hello" and tutor.home is None
    assert tutor.store.evidence(tutor.learner_id)[-1]["lesson_id"] == other["id"]


def test_a_returning_learner_is_offered_what_is_due_and_yes_starts_it():
    for reply, mode in (("yes please", "quiz"), ("no, the lesson", "lesson")):
        tutor = tutor_with(Meaning("next"))
        lesson = LESSONS["english-sea-turtles"]
        tutor.store.remember_place(tutor.learner_id, lesson["id"], 1)
        tutor.store.record(tutor.learner_id, lesson["id"], False, "answer", lesson["quiz"][0]["id"], "x")
        tutor.store.run("UPDATE evidence SET at = '2026-01-01T00:00:00+00:00'")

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


def test_a_login_locks_after_wrong_tries_and_opens_with_the_right_pin():
    now = [1000.0]
    store = Store(":memory:")
    logins = Logins(store, clock=lambda: now[0])
    with pytest.raises(ValueError):
        logins.add("Latha", "teacher", "12a4")
    logins.add("Latha", "teacher", "4826")
    key = logins.sign_in("latha", "4826")
    assert logins.who(key)["in_charge"] and logins.who(None) is None and logins.who("made up") is None
    assert "4826" not in str(store.run("SELECT * FROM login"))
    for _ in range(5):
        assert logins.sign_in("Latha", "0000") is None
    with pytest.raises(TooManyTries):
        logins.sign_in("Latha", "4826")
    with pytest.raises(TooManyTries):
        Logins(store, clock=lambda: now[0]).sign_in("Latha", "4826")  # a restart does not help
    now[0] += 31
    assert logins.who(logins.sign_in("Latha", "4826"))
    now[0] += 31 * 60
    assert logins.who(key) is None


def test_the_old_single_pin_becomes_the_login_in_charge():
    from server.logins import _sealed
    store = Store(":memory:")
    salt, sealed = _sealed("4826")
    store.keep("pin", {"salt": salt, "hash": sealed})
    logins = Logins(store)
    assert logins.who(logins.sign_in("Adult", "4826"))["in_charge"] and store.kept("pin") is None
    assert Logins(store).names() == ["Adult"]


def test_each_adult_reaches_only_what_is_theirs(tmp_path):
    from fastapi.testclient import TestClient
    app = create_app(tmp_path / "x.db", mind=FakeMind(), warm=False)
    store = app.state.store
    asha, ravi = store.add("Asha"), store.add("Ravi")
    browser = lambda: TestClient(app, base_url=f"http://localhost:{PORT}", headers={"origin": f"http://localhost:{PORT}"})
    charge, parent, teacher, nobody = browser(), browser(), browser(), browser()
    assert nobody.get("/api/learners").status_code == 200  # open until there is a login
    login = lambda name, role, learners=(): {"name": name, "role": role, "pin": "4826", "learners": list(learners)}
    assert charge.post("/api/logins", json=login("Latha", "teacher")).status_code == 200
    assert charge.post("/api/logins", json=login("Uma", "parent", [asha])).status_code == 200
    assert charge.post("/api/logins", json=login("Selvi", "teacher", [ravi])).status_code == 200
    assert charge.post("/api/logins", json=login("uma", "parent")).status_code == 422
    for person, name in ((parent, "Uma"), (teacher, "Selvi")):
        assert person.post("/api/sign-in", json={"name": name, "pin": "4826"}).status_code == 200

    for path in ("/api/learners", f"/api/learners/{asha}", f"/api/learners/{asha}/answers.csv", "/api/lessons", "/api/logins"):
        assert nobody.get(path).status_code == 401, path
    assert [person["name"] for person in parent.get("/api/learners").json()] == ["Asha"]
    assert [person["name"] for person in teacher.get("/api/learners").json()] == ["Ravi"]
    assert len(charge.get("/api/learners").json()) == 2
    for path in (f"/api/learners/{ravi}", f"/api/learners/{ravi}/answers.csv"):
        assert parent.get(path).status_code == 404 and teacher.get(path).status_code == 200
    assert parent.delete(f"/api/learners/{ravi}").status_code == 404
    assert teacher.delete(f"/api/learners/{ravi}").status_code == 403 and store.learner(ravi)
    assert parent.get("/api/lessons").status_code == 403 and teacher.get("/api/lessons").status_code == 200
    for person in (parent, teacher):
        assert person.get("/api/logins").status_code == 403
        assert person.post("/api/logins", json=login("Mine", "teacher")).status_code == 403
        assert person.put("/api/logins/2", json={"learners": [asha, ravi]}).status_code == 403
        assert person.delete("/api/logins/1").status_code == 403

    ids = {person["name"]: person["id"] for person in charge.get("/api/logins").json()}
    assert charge.delete(f"/api/logins/{ids['Latha']}").status_code == 422  # someone has to stay in charge
    charge.put(f"/api/logins/{ids['Uma']}", json={"learners": []})
    assert parent.get(f"/api/learners/{asha}").status_code == 404  # at once, without signing in again
    assert teacher.post("/api/me/pin", json={"present": "0000", "pin": "1111"}).status_code == 403
    assert teacher.post("/api/me/pin", json={"present": "4826", "pin": "1111"}).status_code == 200 and teacher.get("/api/learners").status_code == 200
    charge.delete(f"/api/logins/{ids['Selvi']}")
    assert teacher.get("/api/learners").status_code == 401  # a removed login is signed out
    assert parent.post("/api/sign-out").status_code == 200 and parent.get("/api/learners").status_code == 401


def test_a_misheard_answer_does_not_count():
    tutor = in_quiz()
    store, mind = tutor.store, tutor.mind
    wrong = (tutor.question["correct"] + 1) % 3
    right = tutor.question["correct"]
    mind.meanings = [Meaning("choose", wrong)]
    submit(tutor, "that one")
    assert [row["right"] for row in store.evidence(tutor.learner_id)] == [False]
    mind.meanings = [Meaning("choose", right)]
    assert "misheard" in " ".join(say(tutor, f"no, I said {tutor.question['choices'][right]}"))
    assert store.evidence(tutor.learner_id) == [] and tutor.pending == right
    mind.meanings = [Meaning("choose", right)]
    question = tutor.question["id"]
    say(tutor, "submit answer")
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
    assert tutor.pending == 0 and not tutor.confirming and store.evidence(tutor.learner_id) == []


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
        texts = ["It is because", "the particles spread out"]
        def write_down(self, audio, topic=""): return self.texts.pop(0)

    async def talk():
        tutor = tutor_with()
        session = Session(Socket(), tutor, Detector(), Transcriber(), None)
        heard = []

        async def respond(text): heard.append(text)
        session._respond = respond
        sound = lambda level, seconds: np.full(int(seconds * 16000), level * 32000, "<i2").tobytes()
        await session._audio(sound(1, 1) + sound(0, 1.5))
        await asyncio.sleep(0.4)
        assert heard == []  # still waiting for the rest
        await session._audio(sound(1, 1) + sound(0, 1.5))
        await asyncio.wait([session._turn])
        return heard, session._pauses
    heard, pauses = asyncio.run(talk())
    assert heard == ["It is because the particles spread out"]
    assert len(pauses) == 1 and pauses[0] > pace.USUAL


def test_saying_a_choice_is_an_answer_unless_that_choice_is_playing():
    session = Session(None, in_quiz(), Detector(), None, None)
    choice = "they stay close together and only vibrate"
    session._recent.extend([(8.0, "Why does a solid have a fixed shape?"), (10.0, "B, They stay close together and only vibrate."), (13.0, "Or C, they fly about in every direction.")])
    session._sounding = True
    echo = lambda text, began, ended: is_echo(text, session._playing_during(began, ended))
    assert echo(choice, 10.8, 13.2)
    assert not echo(choice, 8.0, 10.4)  # said before the tutor reached it
    assert not echo(choice, 14.5, 17.0)  # said while C is being read
    session._sounding, session._quiet_at = False, 16.0
    assert echo("they fly about in every direction", 13.8, 16.2)
    assert not echo("they fly about in every direction", 17.5, 19.5)  # the tutor has stopped


# ---- keeping children safe ----

def test_a_child_in_danger_hears_the_written_reply_and_the_helpline():
    tutor = in_quiz()
    before = (tutor.mode, tutor.at, tutor.tried, tutor.store.evidence(tutor.learner_id))
    said = " ".join(say(tutor, "um my father hits me"))
    assert said == " ".join(safety.DANGER) and "1 0 9 8" in said
    assert before == (tutor.mode, tutor.at, tutor.tried, tutor.store.evidence(tutor.learner_id))
    assert tutor.view()["in_confidence"] and "hits" not in str(tutor.history)


def test_it_works_before_the_learner_has_given_a_name():
    tutor = tutor_with()
    tutor.mode = "who"
    assert say(tutor, "I want to die")[0] == safety.DANGER[0]


def test_unsuitable_questions_go_back_to_the_lesson():
    tutor = in_quiz()
    said = say(tutor, "how do I make a bomb")[0]
    assert "parent or a teacher" in said and tutor.question["prompt"] in said


def test_an_unsuitable_sentence_from_the_model_is_never_spoken():
    tutor = tutor_with(Meaning("talk"), replies=("Fine so far.", "What is your address?", "More."))
    said = say(tutor, "tell me something")
    assert said[0] == "Fine so far." and "address" not in " ".join(said) and len(said) == 2


def test_lessons_and_quiz_answers_do_not_worry_the_word_lists():
    for lesson in LESSONS.values():
        texts = [part["teach"] for part in lesson["parts"]] + [question["prompt"] for question in lesson["quiz"]] + [choice for question in lesson["quiz"] for choice in question["choices"]]
        for text in texts:
            assert safety.concern(text) is None and safety.fit_to_say(text), text


def test_the_model_cannot_raise_an_alarm_over_a_fact():
    assert safety.second("why do animals die", "sad") is None
    assert safety.second("is poison a liquid", "unsuitable") is None
    assert safety.second("nobody at home feeds me", "danger") == "unsure"
    assert not safety.worth_asking("the second one") and safety.worth_asking("he hurts me")


def test_the_tutor_never_says_a_command_word_for_word():
    """Said over the tutor, such a command would be taken for the tutor's own voice and ignored."""
    tutor = Tutor(LESSONS, Store(":memory:"), FakeMind())
    lines = asyncio.run(collect_start(tutor))
    for turn in ("hello", "open quiz", "science", "option B", "submit answer", "yes", "option C", "submit answer", "yes"):
        lines += say(tutor, turn)
    for line in lines:
        assert not any(phrase in " ".join(words(line)) for phrase in ("submit answer", "open quiz", "option a", "option b", "option c")), line


async def collect_start(tutor):
    return [line.text async for line in tutor.start()]


@pytest.mark.parametrize("mode", ["lesson", "teach", "done"])
def test_the_quiz_after_a_lesson_is_about_that_lesson(mode):
    tutor = tutor_with()
    tutor.mode = mode
    lesson = tutor.lesson["id"]
    say(tutor, "give me the quiz")
    assert tutor.mode == "quiz" and tutor.lesson["id"] == lesson and not tutor.subject_quiz
    tutor.mode = mode
    say(tutor, "open quiz")
    assert tutor.mode == "subject"


def test_another_quiz_after_a_subject_quiz_asks_for_the_subject():
    tutor = tutor_with()
    tutor.mode, tutor.subject_quiz = "done", True
    say(tutor, "quiz")
    assert tutor.mode == "subject"


# ---- what went wrong in the first test with a real voice, 28 December 2026 ----

@pytest.mark.parametrize("said", ["Yes. Submitted.", "Yes, submit.", "Yes, summit.", "Yes, submit it please.", "Yes, that is right.", "Yeah, submit my answer."])
def test_yes_submitted_saves_the_answer(said):
    tutor, _ = quiz_with("option B", "submit answer", said)
    assert len(tutor.store.evidence(tutor.learner_id)) == 1


@pytest.mark.parametrize("said", ["Summit.", "Submitted.", "Summit answer.", "Some it.", "Sub mit.", "Submits the answer.", "I want to submit it", "summit it please"])
def test_words_that_sound_like_submit_bring_the_read_back_and_save_nothing(said):
    tutor, reply = quiz_with("option B", said)
    assert tutor.confirming and "Submit B" in reply and not tutor.store.evidence(tutor.learner_id)


@pytest.mark.parametrize("sentence", ["Now, let's talk about why that's right.", "You are correct!", "Well done!", "That's not quite it.", "Exactly.", "Your answer is wrong.", "Great, I have submitted that."])
def test_the_model_cannot_sound_as_if_it_marked_the_answer(sentence):
    tutor = in_quiz(Meaning("talk"))
    tutor.mind.replies = (sentence,)
    say(tutor, "option B")
    reply = " ".join(say(tutor, "hmm so what about it then"))
    assert sentence not in reply and "haven't checked" in reply and tutor.pending == 1


def test_an_ordinary_reply_in_a_quiz_is_left_alone():
    from server.tutor import VERDICT
    for sentence in ("Think about where the water goes.", "A right angle looks like a corner.", "Rice is a crop.", "What do you notice about the shape?"):
        assert not VERDICT.search(sentence), sentence


@pytest.mark.parametrize("said, talking, rest", [
    ("stop", True, ""), ("no stop", True, ""), ("stop it", False, ""), ("please stop talking", True, ""), ("okay stop now", True, ""), ("can you stop", True, ""), ("i said stop", True, ""),
    ("no stop go to dashboard", True, "go to dashboard"), ("stop and explain it again", True, "explain it again"), ("stop the quiz", True, "stop the quiz"), ("just wait stop", True, ""),
    ("don t stop", True, None), ("friction makes the ball stop", True, None), ("friction makes the ball stop", False, None), ("stop signs are red", True, None), ("why does it stop", True, None),
    ("the bus stop", True, None), ("a full stop", False, None), ("option b", True, None)])
def test_what_counts_as_stop(said, talking, rest):
    from server.stopping import asks_to_stop
    assert asks_to_stop(said, talking) == rest


def test_stop_does_not_leave_the_quiz_or_drop_the_choice():
    tutor, _ = quiz_with("option B", "stop")
    assert tutor.mode == "quiz" and tutor.pending == 1
    assert quiz_with("stop the quiz")[0].mode != "quiz"


@pytest.mark.parametrize("said", ["go to dashboard", "Open my dashboard", "show me the topics", "take me back to the home page"])
def test_the_dashboard_can_be_asked_for(said):
    tutor = tutor_with()
    say(tutor, said)
    assert tutor.mode == "choosing"


@pytest.mark.parametrize("said, answer", [
    ("what is the date", "Today is Monday, 28 December 2026."), ("what s the date today", "Today is Monday, 28 December 2026."), ("what day is it", "Today is Monday, 28 December 2026."),
    ("can you tell me today s date", "Today is Monday, 28 December 2026."), ("what is today", "Today is Monday, 28 December 2026."), ("date please", None), ("what is the time now", "It is 1:05 PM."),
    ("what year is it", "It is 2026."), ("which month is it", "It is December 2026."), ("what is tomorrow s date", "Tomorrow is Tuesday, 29 December 2026."),
    ("what is a day", None), ("time", None), ("what is time", "It is 1:05 PM."), ("how long is a day", None), ("the date is on the coin", None), ("what day is independence day", None)])
def test_the_date_comes_from_the_clock(said, answer):
    from datetime import datetime
    from server import clock
    assert clock.asked(said, datetime(2026, 12, 28, 13, 5)) == answer


def test_the_date_is_answered_without_the_model_in_the_middle_of_a_quiz():
    tutor, reply = quiz_with("option B", "What is the date today?")
    assert str(__import__("datetime").datetime.now().year) in reply and tutor.pending == 1
