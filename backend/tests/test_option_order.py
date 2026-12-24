"""Options are shown in each learner's own order, and that never changes what is right.

The random cases use fixed seeds, so a failure can be repeated.
"""

from collections import Counter
from itertools import permutations
import json
import math
import random
import sqlite3
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.db.database import Database
from app.db.seed import ALL_QUESTIONS
from app.main import app
from app.quiz.grading import options_of, right_option, same_answer
from app.quiz.option_order import fixed_order_reason, presented_order

QUESTION = "matter-gas-space"


def learners(count, seed):
    source = random.Random(seed)
    return [str(UUID(int=source.getrandbits(128), version=4)) for _ in range(count)]


def right_place(options, accepted):
    """The position of the one right option."""
    accepted = {same_answer(answer) for answer in accepted}
    places = [index for index, option in enumerate(options) if same_answer(option) in accepted]
    assert len(places) == 1
    return places[0]


# --- The order itself ---


@pytest.mark.parametrize("question", ALL_QUESTIONS, ids=lambda question: question["id"])
def test_no_option_is_lost_or_repeated_and_one_stays_right(question) -> None:
    for learner in learners(40, question["id"]):
        shown = presented_order(learner, question["id"], question["prompt"], question["choices"])
        assert sorted(shown) == sorted(question["choices"])
        right_place(shown, question["accepted_answers"])


def test_random_questions_keep_their_options_and_their_order() -> None:
    source = random.Random(20261225)
    words = [f"word{number}" for number in range(200)]
    for _ in range(3000):
        options = [" ".join(source.sample(words, source.randint(1, 4))) for _ in range(source.randint(2, 8))]
        if len(set(options)) < len(options):
            continue
        learner, question = str(source.random()), str(source.random())
        shown = presented_order(learner, question, "Which one?", options)
        assert sorted(shown) == sorted(options)
        assert shown == presented_order(learner, question, "Which one?", options)
        # The order in the question bank leaves no trace.
        assert shown == presented_order(learner, question, "Which one?", source.sample(options, len(options)))


def test_every_order_is_equally_likely() -> None:
    options = ["Friction", "Gravity", "Magnetism", "Pressure"]
    sample = learners(24_000, 1)
    seen = Counter(tuple(presented_order(learner, "q", "Which force?", options)) for learner in sample)
    assert set(seen) == set(permutations(options))
    expected = len(sample) / 24
    chi_square = sum((count - expected) ** 2 / expected for count in seen.values())
    # 23 degrees of freedom: a fair shuffle passes 49.7 in 999 of 1000 samples.
    assert chi_square < 49.7


def test_one_question_does_not_predict_the_next() -> None:
    """The same learner's orders for two questions are independent."""
    options = ["Friction", "Gravity", "Magnetism"]
    pairs = Counter(
        (
            presented_order(learner, "matter-gas-space", "Which force?", options).index("Gravity"),
            presented_order(learner, "matter-water-states", "Which force?", options).index("Gravity"),
        )
        for learner in learners(9_000, 2)
    )
    chi_square = sum((pairs[a, b] - 1000) ** 2 / 1000 for a in range(3) for b in range(3))
    # 8 degrees of freedom, 999 of 1000.
    assert chi_square < 26.1


def test_always_choosing_one_position_scores_no_better_than_chance() -> None:
    """Every seeded question that may be shuffled, shown once to each of 1,000 learners."""
    questions = [q for q in ALL_QUESTIONS if not fixed_order_reason(q["prompt"], q["choices"])]
    assert len(questions) >= 70
    hits = Counter()
    for learner in learners(1_000, 3):
        for question in questions:
            shown = presented_order(learner, question["id"], question["prompt"], question["choices"])
            hits[right_place(shown, question["accepted_answers"])] += 1
    for index in range(4):
        chances = [1 / len(q["choices"]) for q in questions if index < len(q["choices"])]
        expected = 1_000 * sum(chances)
        deviation = math.sqrt(1_000 * sum(chance * (1 - chance) for chance in chances))
        # Four standard deviations: a fair order fails this once in about 16,000 samples, and one
        # of the four positions once in about 4,000.
        assert abs(hits[index] - expected) < 4 * deviation


# --- Options that must stay where they are ---


@pytest.mark.parametrize(
    ("prompt", "options"),
    [
        ("Which are gases?", ["Oxygen", "Nitrogen", "Hydrogen", "All of the above"]),
        ("Which is a gas?", ["Iron", "Gold", "Copper", "None of the above."]),
        ("Which is a gas?", ["Iron", "Gold", "None of these"]),
        ("Which is true?", ["Ice floats", "Ice is solid", "Both are true"]),
        ("Which is true?", ["Ice floats", "Ice sinks", "Both", "Neither"]),
        ("Which are metals?", ["Iron", "Gold", "Both A and B", "Wood"]),
        ("Which are metals?", ["Iron", "Gold", "A and B only", "Wood"]),
        ("Which are metals?", ["Iron", "Gold", "Only B.", "Wood"]),
        ("Which are metals?", ["Iron", "Gold", "(a) and (b)", "Wood"]),
        ("Which are metals?", ["Iron", "Gold", "Options 1 and 2", "Wood"]),
        ("Which are metals?", ["Iron", "Gold", "The first two", "Wood"]),
        ("Which are metals?", ["Iron", "Gold", "Any of them"]),
        ("Which are metals?", ["Iron", "Gold", "The option above"]),
        ("Which are metals?", ["Iron", "Gold", "All of the above are correct"]),
        ("Which are metals?", ["Iron", "Gold", "None of the above is correct"]),
        ("Which are metals?", ["Iron", "Gold", "Tin", "Both a and b"]),
        ("Which are metals?", ["Iron", "Gold", "Tin", "a and b only"]),
        ("Which are metals?", ["Iron", "Gold", "Tin", "Only b"]),
        ("Which are metals?", ["Iron", "Gold", "Tin", "Neither a nor b"]),
        ("Which are metals?", ["Iron", "Gold", "Tin", "Both 1 and 2"]),
        ("Which are metals?", ["Iron", "Gold", "Tin", "1 and 2 only"]),
        ("Which are metals?", ["Iron", "Gold", "Tin", "(i) and (ii)"]),
        ("Which are metals?", ["Iron", "Gold", "Tin", "All three"]),
        ("Which are metals?", ["Iron", "Gold", "Tin", "None of the three"]),
        ("Which are metals?", ["Iron rusts", "Gold rusts", "Both the statements are true"]),
        ("Which are metals?", ["Iron", "Gold", "None of the given options"]),
        ("எது உலோகம்?", ["இரும்பு", "தங்கம்", "மேற்கண்ட அனைத்தும்"]),
        ("Which vitamin?", ["Vitamin A", "Vitamin B", "Vitamin C", "Vitamin D"]),
        ("Which corner is it?", ["A", "B", "C", "D"]),
        ("Which corner is it?", ["a", "b", "c"]),
        ("Which comes next?", ["Step 1", "Step 2", "Step 3"]),
        ("Which planet is it?", ["First", "Second", "Third"]),
        ("Which statement?", ["i", "ii", "iii"]),
        ("How many people?", ["0-10", "11-20", "21-30", "31-40"]),
        ("How many people?", ["Less than 5", "5 to 10", "More than 10"]),
        ("How often?", ["Never", "Sometimes", "Often", "Always"]),
        ("Why is option B wrong?", ["It is cold", "It is hot"]),
        ("Is the first option a metal?", ["Yes", "It is not"]),
        ("Which is a gas?", ["Oxygen", "oxygen ", "Iron"]),
        ("Which is a gas?", ["Oxygen.", "Oxygen", "Iron"]),
    ],
)
def test_options_that_depend_on_their_place_are_not_moved(prompt, options) -> None:
    assert fixed_order_reason(prompt, options)
    for learner in learners(30, 4):
        assert presented_order(learner, "q", prompt, options) == options


@pytest.mark.parametrize(
    "options",
    [
        ["10", "100", "1000", "10000"],
        ["45°", "90°", "180°"],
        ["6:9", "2:3", "4:6"],
        ["A type of turtle", "The migration path", "A disease"],
        ["R.K. Narayan", "Dr. B.R. Ambedkar", "C. V. Raman"],
        ["Yes", "No"],
        ["True", "False"],
        ["He was India's first President", "He was the first Prime Minister", "He drew the flag"],
        ["Directly above the point", "Beside the point", "Under the ruler"],
        ["n + 5", "n − 5", "5n"],
        ["Article 12", "Article 14", "Article 17"],
        ["Pacific, Atlantic, Indian", "Indian, Pacific, Atlantic"],
        ["37 °C", "100 °C", "0 °C"],
        ["(2, 3)", "(3, 2)", "(0, 5)"],
        ["Iron", "Gold", "Copper", "Silver", "Tin"],
    ],
)
def test_options_that_stand_alone_are_moved(options) -> None:
    assert fixed_order_reason("Which one is right?", options) is None
    orders = {tuple(presented_order(learner, "q", "Which one is right?", options)) for learner in learners(1_500, 5)}
    assert len(orders) == math.factorial(len(options))


@pytest.mark.parametrize(
    ("options", "accepted"),
    [
        ("", '["Solid"]'),
        ("not json", '["Solid"]'),
        ("null", '["Solid"]'),
        ("{}", '["Solid"]'),
        ('"Solid"', '["Solid"]'),
        ('["Solid"]', '["Solid"]'),
        ('["Solid", ""]', '["Solid"]'),
        ('["Solid", 3]', '["Solid"]'),
        ('["Solid", "Gas"]', "not json"),
        ('["Solid", "Gas"]', "null"),
        ('["Solid", "Gas"]', '"Solid"'),
        ('["Solid", "Gas"]', "[]"),
        ('["Solid", "Gas"]', '["solid", null]'),
        # Nobody could be right.
        ('["Solid", "Gas"]', '["Liquid"]'),
        # Both would be marked right, although only one has its capital letter.
        ('["I live in delhi", "I live in Delhi"]', '["I live in Delhi"]'),
        # Longer than an answer may be, so nobody could send it.
        (json.dumps(["Solid", "x" * 201]), '["Solid"]'),
    ],
)
def test_a_question_that_cannot_be_marked_fairly_has_no_options(options, accepted) -> None:
    assert options_of({"choices_json": options, "accepted_answers_json": accepted}) == []


def test_every_seeded_question_can_be_asked() -> None:
    for question in ALL_QUESTIONS:
        stored = {
            "choices_json": json.dumps(question["choices"]),
            "accepted_answers_json": json.dumps(question["accepted_answers"]),
        }
        assert options_of(stored) == question["choices"], question["id"]
        assert right_option(stored) in question["choices"]


def test_the_two_unicode_forms_of_one_word_are_the_same_answer() -> None:
    assert same_answer("Café  au lait") == same_answer("CAFE\u0301 au lait")


# --- Through the API ---


@pytest.fixture
def api(tmp_path, monkeypatch):
    path = tmp_path / "option-order.sqlite3"
    monkeypatch.setenv("VOICE2LEARN_DATABASE_PATH", str(path))
    get_settings.cache_clear()
    with TestClient(app) as client:
        yield client, path
    get_settings.cache_clear()


def sign_up(client):
    body = client.post(
        "/api/auth/register", json={"nickname": f"synthetic-{uuid4().hex[:8]}", "pin": "1234"}
    ).json()
    return body["student"]["id"], {"Authorization": f"Bearer {body['access_token']}"}


def next_question(client, learner, headers, subject="science"):
    response = client.get(f"/api/quiz/next?learner_id={learner}&subject={subject}", headers=headers)
    assert response.status_code == 200
    return response.json()["question"]


def send(client, learner, headers, question, answer, attempt=None):
    return client.post(
        "/api/quiz/answer",
        headers=headers,
        json={
            "learner_id": learner,
            "question_id": question,
            "answer": answer,
            "attempt_id": attempt or str(uuid4()),
        },
    )


def test_the_order_is_the_same_on_every_request_and_after_a_restart(api) -> None:
    client, path = api
    learner, headers = sign_up(client)
    first = next_question(client, learner, headers)
    assert all(next_question(client, learner, headers) == first for _ in range(5))
    assert Database(path).get_next_question(learner, "science")["choices"] == first["choices"]


def test_the_question_never_says_which_option_is_right(api) -> None:
    client, _ = api
    learner, headers = sign_up(client)
    question = next_question(client, learner, headers)
    assert set(question) == {"id", "lesson_id", "topic", "difficulty", "prompt", "choices", "hint"}


def test_a_whole_quiz_is_graded_by_the_words_that_were_shown(api) -> None:
    """Answers every question of every subject, right and wrong in turn, at whatever place it was shown."""
    client, path = api
    bank = {question["id"]: question for question in ALL_QUESTIONS}
    learner, headers = sign_up(client)
    points = answered = 0
    for subject in ("science", "mathematics", "english", "social_science"):
        while question := next_question(client, learner, headers, subject):
            accepted = bank[question["id"]]["accepted_answers"]
            right = right_place(question["choices"], accepted)
            place = right if answered % 2 else (right + 1) % len(question["choices"])
            result = send(client, learner, headers, question["id"], question["choices"][place]).json()
            assert result["correct"] is (place == right)
            # The feedback names the option in the words that were on the screen.
            assert result["correct_answer"] == question["choices"][right]
            points += result["points_awarded"]
            answered += 1
    assert answered == len(ALL_QUESTIONS)
    progress = client.get(f"/api/progress/{learner}", headers=headers).json()
    assert progress["points"] == points == 15 * (answered // 2)
    with sqlite3.connect(path) as connection:
        for question_id, answer, correct in connection.execute(
            "SELECT question_id, submitted_answer, is_correct FROM attempts"
        ):
            accepted = {same_answer(item) for item in bank[question_id]["accepted_answers"]}
            assert bool(correct) is (same_answer(answer) in accepted)


# The last one is in the answer key, but it is not an option, so it was never on the screen.
@pytest.mark.parametrize("answer", ["B", "Option B", "Its particles were painted blue", "particles spread out"])
def test_words_that_are_not_on_the_question_do_not_use_up_the_answer(api, answer) -> None:
    client, path = api
    learner, headers = sign_up(client)
    refused = send(client, learner, headers, QUESTION, answer)
    assert refused.status_code == 409
    with sqlite3.connect(path) as connection:
        assert connection.execute("SELECT COUNT(*) FROM attempts").fetchone()[0] == 0
    assert next_question(client, learner, headers)["id"] == QUESTION
    assert send(client, learner, headers, QUESTION, "Its particles spread out").json()["correct"] is True


def test_an_attempt_id_is_never_used_for_two_questions(api) -> None:
    client, _ = api
    learner, headers = sign_up(client)
    attempt = str(uuid4())
    assert send(client, learner, headers, QUESTION, "Its particles spread out", attempt).status_code == 200
    assert send(client, learner, headers, "matter-water-states", "Freezing", attempt).status_code == 409
    assert client.get(f"/api/progress/{learner}", headers=headers).json()["points"] == 15


def test_a_page_with_an_older_order_is_graded_by_words(api, monkeypatch) -> None:
    client, _ = api
    learner, headers = sign_up(client)
    old = new = next_question(client, learner, headers)["choices"]
    for version in range(100):
        monkeypatch.setattr("app.quiz.option_order._ORDER_VERSION", f"version-{version}")
        new = next_question(client, learner, headers)["choices"]
        if new.index("Its particles spread out") != old.index("Its particles spread out"):
            break
    assert new != old
    place = right_place(old, ["Its particles spread out"])
    assert send(client, learner, headers, QUESTION, old[place]).json()["correct"] is True


def test_answers_saved_before_this_change_keep_their_result(api) -> None:
    client, path = api
    learner, headers = sign_up(client)
    attempt = str(uuid4())
    with sqlite3.connect(path) as connection:
        connection.execute(
            "INSERT INTO attempts VALUES (?, ?, ?, 'It has a fixed shape', 0, 0, '2026-10-01T00:00:00+00:00')",
            (attempt, learner, QUESTION),
        )
    saved = client.get(f"/api/quiz/attempts/{attempt}?learner_id={learner}", headers=headers).json()["result"]
    assert saved["correct"] is False
    again = send(client, learner, headers, QUESTION, "Its particles spread out").json()
    assert again["duplicate_submission"] is True
    assert again["points_awarded"] == 0
    assert again["recorded_answer"] == "It has a fixed shape"


def test_a_damaged_question_is_passed_over(api) -> None:
    client, path = api
    learner, headers = sign_up(client)
    with sqlite3.connect(path) as connection:
        connection.execute("UPDATE questions SET accepted_answers_json = 'damaged' WHERE id = ?", (QUESTION,))
    question = next_question(client, learner, headers)
    assert question and question["id"] != QUESTION
    with sqlite3.connect(path) as connection:
        connection.execute("UPDATE questions SET choices_json = 'damaged' WHERE subject_id = 'science'")
    assert next_question(client, learner, headers) is None


def test_a_question_with_six_options_works(api) -> None:
    client, path = api
    learner, headers = sign_up(client)
    options = ["Iron", "Gold", "Copper", "Silver", "Tin", "Zinc"]
    with sqlite3.connect(path) as connection:
        connection.execute(
            "UPDATE questions SET choices_json = ?, accepted_answers_json = '[\"tin\"]' WHERE id = ?",
            (json.dumps(options), QUESTION),
        )
    shown = next_question(client, learner, headers)["choices"]
    assert sorted(shown) == sorted(options)
    result = send(client, learner, headers, QUESTION, shown[shown.index("Tin")]).json()
    assert result["correct"] is True and result["correct_answer"] == "Tin"
