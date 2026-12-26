"""Full lessons by voice: every chapter reaches its own lesson, and nothing else can be opened."""

import json
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.agent.runtime import AgentRuntime, is_valid_route
from app.agent.schemas import AgentContext, AgentRunRequest
from app.api.dependencies import get_database
from app.curriculum.resolver import CurriculumResolver, topic_of
from app.db.curriculum_seed import CURRICULUM_CHAPTERS, FULL_LESSON_OF, RENAMED_LESSONS
from app.db.database import Database
from app.main import app
from app.voice.meaning import interpret, scene_of

CURRICULUM = Path(__file__).resolve().parents[1] / "data" / "curriculum"
OFFLINE = SimpleNamespace(groq_api_key=None, groq_agent_model="", groq_timeout_seconds=1)
# What databases made by earlier versions hold.
OLD_LINKS = {
    "eng-term1-ch02": "english-trees-walked",
    "eng-term1-ch03": "english-spices-lands",
    "math-term1-ch01": "math-large-numbers",
    "math-term1-ch02": "math-algebra-intro",
    "math-term1-ch03": "math-ratio-proportion",
    "sci-term1-ch04": "science-plant-world",
    **dict.fromkeys(
        ["math-term1-ch04", "math-term1-ch05", "math-term1-ch06", "sci-term1-ch02", "sci-term1-ch05", "sci-term1-ch06"]
        + ["sci-term1-ch07", "soc-term1-ch02", "soc-term1-ch04", "soc-term1-ch06", "soc-term1-ch07"]
    ),
}


def make(folder: Path, loaded: bool) -> Database:
    database = Database(folder / f"{loaded}.sqlite3")
    database.initialize()
    if loaded:
        # The same summaries that the curriculum loader adds.
        with database.connection() as connection:
            for file in sorted(CURRICULUM.glob("*.json")):
                for chapter in json.loads(file.read_text(encoding="utf-8"))["chapters"]:
                    for concept in chapter["concepts"]:
                        connection.execute(
                            "INSERT OR IGNORE INTO curriculum_concepts VALUES (?, ?, ?, ?, ?, ?)",
                            (concept["id"], chapter["id"], concept["title"], concept["summary"],
                             json.dumps(concept["key_points"]), concept["display_order"]),
                        )
    return database


@pytest.fixture(scope="module", params=[False, True], ids=["new", "loaded"])
def database(request, tmp_path_factory):
    return make(tmp_path_factory.mktemp("lessons"), request.param)


@pytest.fixture(scope="module")
def loaded(tmp_path_factory):
    return make(tmp_path_factory.mktemp("lessons"), True)


def talk(database: Database):
    """A learner who speaks. It goes through the same two steps as in the browser."""
    runtime = AgentRuntime(database, CurriculumResolver(database), OFFLINE)
    state = SimpleNamespace(choices=[])

    def say(text: str, screen: str = "/dashboard"):
        heard = interpret(text, scene_of({"screen": screen}, runtime.topics))
        assert heard.command is None, heard
        prompt = text if state.choices else heard.request or text
        context = AgentContext(current_url=screen, choosing=state.choices)
        reply = runtime.run(AgentRunRequest(prompt=prompt, context=context))
        state.choices = reply.choices
        return reply

    return say


CHAPTERS = [(c["id"], c["subject_id"], c["chapter_number"], topic_of(c["title"])) for c in CURRICULUM_CHAPTERS]
SPOKEN = {"science": "science", "mathematics": "maths", "english": "english", "social_science": "social science"}


@pytest.mark.parametrize(("chapter", "subject", "number", "topic"), CHAPTERS, ids=[c[0] for c in CHAPTERS])
def test_every_full_lesson_opens_by_name_and_by_number(database, chapter, subject, number, topic) -> None:
    address = f"/lesson/{FULL_LESSON_OF[chapter]}"
    assert database.get_lesson(FULL_LESSON_OF[chapter])
    for words in (f"open the full lesson on {topic}", f"full lesson {SPOKEN[subject]} chapter {number}"):
        reply = talk(database)(words)
        assert (reply.status, reply.target_url) == ("completed", address), words


@pytest.mark.parametrize(("chapter", "subject", "number", "topic"), CHAPTERS, ids=[c[0] for c in CHAPTERS])
def test_a_bare_topic_keeps_the_summary_and_offers_the_full_lesson(database, chapter, subject, number, topic) -> None:
    say = talk(database)
    first = say(f"{SPOKEN[subject]} chapter {number}")
    concepts = database.get_chapter(chapter)["concepts"]
    if not concepts:
        assert first.target_url == f"/lesson/{FULL_LESSON_OF[chapter]}" and "only the full lesson" in first.final_message
        return
    assert first.target_url == f"/concept/{concepts[0]['id']}" and "Say full lesson" in first.final_message
    assert say("full lesson", first.target_url).target_url == f"/lesson/{FULL_LESSON_OF[chapter]}"
    assert say("short lesson", f"/lesson/{FULL_LESSON_OF[chapter]}").target_url == first.target_url


def test_the_number_may_follow_the_words_full_lesson(database) -> None:
    assert talk(database)("open english full lesson chapter 3").target_url == f"/lesson/{FULL_LESSON_OF['eng-term1-ch03']}"


def test_old_databases_reach_the_same_lessons_and_are_not_rewritten(tmp_path) -> None:
    database = make(tmp_path, False)
    with database.connection() as connection:
        for chapter, link in OLD_LINKS.items():
            connection.execute("UPDATE curriculum_chapters SET lesson_id = ? WHERE id = ?", (link, chapter))
    database.initialize()
    assert {chapter: database.get_chapter(chapter)["lesson_id"] for chapter in FULL_LESSON_OF} == FULL_LESSON_OF
    with database.connection() as connection:
        stored = connection.execute("SELECT lesson_id FROM curriculum_chapters WHERE id = 'sci-term1-ch04'").fetchone()[0]
    assert stored == "science-plant-world"


def test_a_link_to_another_subject_is_never_followed(tmp_path) -> None:
    database = make(tmp_path, False)
    with database.connection() as connection:
        connection.execute("UPDATE curriculum_chapters SET lesson_id = 'maths-algebra' WHERE id = 'sci-term1-ch02'")
    assert talk(database)("full lesson on force and motion").target_url == "/lesson/science-force-motion"
    assert database.chapter_of_lesson("maths-algebra")["subject_id"] == "mathematics"
    with database.connection() as connection:
        connection.execute("PRAGMA foreign_keys = OFF")
        connection.execute("DELETE FROM questions WHERE lesson_id = 'science-force-motion'")
        connection.execute("DELETE FROM lessons WHERE id = 'science-force-motion'")
    reply = talk(database)("full lesson on force and motion")
    assert reply.target_url is None and "no full lesson" in reply.final_message


@pytest.mark.parametrize(
    "words",
    [
        "full lesson science chapter 99",
        "full lesson geography unit 5",
        "full lesson on cricket",
        "full lesson ../../admin",
        "full lesson https://example.com/lesson/invented",
        "full lesson",
    ],
)
def test_words_that_name_no_lesson_open_nothing(database, words: str) -> None:
    reply = talk(database)(words)
    assert reply.target_url is None and reply.final_message


@pytest.mark.parametrize(
    "words",
    [
        "I don't want the full lesson on plants",
        "miss told us to read the full lesson on plants",
        "the full lesson on plants is hard",
    ],
)
def test_talking_about_a_full_lesson_does_not_open_it(database, words: str) -> None:
    runtime = AgentRuntime(database, CurriculumResolver(database), OFFLINE)
    heard = interpret(words, scene_of({"screen": "/dashboard"}, runtime.topics))
    assert heard.command is None and heard.request is None


@pytest.mark.parametrize(
    ("answer", "address"),
    [
        ("the world of animals", "/lesson/science-world-of-animals"),
        ("um animals please", "/lesson/science-world-of-animals"),
        ("the second one", "/lesson/science-world-of-animals"),
        ("no, I meant force and motion", "/lesson/science-force-motion"),
        ("maths chapter 2", "/lesson/maths-algebra"),
        ("no", None),
    ],
)
def test_several_lessons_fit_and_the_learner_chooses(database, answer: str, address: str | None) -> None:
    say = talk(database)
    asked = say("full lesson on the world of")
    assert asked.target_url is None and len(asked.choices) == 3
    assert "Plants" in asked.final_message and "Animals" in asked.final_message
    reply = say(answer)
    assert (reply.target_url, reply.choices) == (address, [])


def test_an_answer_that_fits_nothing_asks_again(database) -> None:
    say = talk(database)
    asked = say("full lesson on plants and animals")
    again = say("bananas and cricket")
    assert again.target_url is None and again.choices == asked.choices
    assert say("plants").target_url == "/lesson/science-world-of-plants"


@pytest.mark.parametrize(
    ("words", "concept", "full"),
    [
        ("full lesson on the crocodile", "eng-ch01-c02", "english-sea-turtles"),
        ("full lesson on degrees of comparison", "eng-ch02-c02", "english-when-trees-walked"),
        ("full lesson on prepositions", "eng-ch03-c02", "english-visitor-distant-lands"),
    ],
)
def test_a_topic_with_only_a_summary_says_so_and_offers_both(loaded, words, concept, full) -> None:
    for answer, address in (("short one", f"/concept/{concept}"), ("the full lesson", f"/lesson/{full}")):
        say = talk(loaded)
        asked = say(words)
        assert asked.target_url is None and "only a short lesson" in asked.final_message
        assert say(answer).target_url == address
    assert "read lesson" in talk(loaded)("full lesson", f"/concept/{concept}").final_message


@pytest.mark.parametrize(
    ("url", "valid"),
    [
        ("/lesson/science-measurements", True),
        ("/lesson/", False),
        ("/lesson/a/b", False),
        ("/lesson/../quiz", False),
        ("//lesson/x", False),
        ("https://example.com/lesson/x", False),
        ("javascript:alert(1)", False),
    ],
)
def test_only_lesson_addresses_are_allowed(url: str, valid: bool) -> None:
    assert is_valid_route(url) is valid


def test_a_model_cannot_open_a_lesson_that_does_not_exist(database) -> None:
    runtime = AgentRuntime(database, CurriculumResolver(database), OFFLINE)
    assert runtime._exists("/lesson/science-measurements") and runtime._exists("/concept/sci-ch01-c01")
    assert not runtime._exists("/lesson/science-invented") and not runtime._exists("/concept/sci-ch99-c01")


@pytest.fixture
def client(tmp_path):
    database = make(tmp_path, True)
    app.dependency_overrides[get_database] = lambda: database
    with TestClient(app) as test_client:
        student = test_client.post("/api/auth/register", json={"nickname": "lesson-place", "pin": "1234", "grade_band": "6-7"}).json()
        test_client.headers["Authorization"] = f"Bearer {student['access_token']}"
        yield test_client, student["student"]["id"], database
    app.dependency_overrides.pop(get_database)


def test_old_bookmarks_lead_to_the_lesson(client) -> None:
    http, _, _ = client
    for old, new in RENAMED_LESSONS.items():
        assert http.get(f"/api/lessons/{old}").json()["id"] == new
    assert http.get("/api/lessons/sci-ch01-c01").json()["id"] == "sci-ch01-c01"


def test_the_last_place_is_a_summary_or_a_full_lesson_and_is_not_progress(client) -> None:
    http, learner, database = client
    place = f"/api/progress/{learner}/position"
    before = http.get(f"/api/progress/{learner}").json()
    summary = {"subject_id": "science", "chapter_id": "sci-term1-ch04", "concept_id": "sci-ch04-c01"}
    save = lambda **where: http.post("/api/progress/position", json={"learner_id": learner, **where})  # noqa: E731

    assert save(**summary).json()["concept_id"] == "sci-ch04-c01"
    saved = save(lesson_id="science-world-of-animals").json()
    assert (saved["lesson_id"], saved["concept_id"], saved["chapter_number"]) == ("science-world-of-animals", None, 5)
    assert http.get(place).json()["lesson_id"] == "science-world-of-animals"
    save(lesson_id="maths-algebra")
    assert http.get(place).json()["lesson_id"] == "maths-algebra"
    assert http.get(place, params={"subject_id": "science"}).json()["lesson_id"] == "science-world-of-animals"
    save(**summary)
    assert (http.get(place).json()["concept_id"], http.get(place).json()["lesson_id"]) == ("sci-ch04-c01", None)
    assert http.get(f"/api/progress/{learner}").json() == before

    assert save(lesson_id="science-invented").status_code == 404
    assert save(lesson_id="maths-algebra", **summary).status_code == 422
    assert save(subject_id="science").status_code == 422
    other = http.post("/api/progress/position", json={"learner_id": "00000000-0000-0000-0000-000000000000", "lesson_id": "maths-algebra"})
    assert other.status_code in {403, 404}


def test_the_quiz_starts_on_the_lesson_and_says_when_it_leaves_it(client) -> None:
    http, learner, database = client
    ask = lambda: http.get(  # noqa: E731
        "/api/quiz/next", params={"learner_id": learner, "subject": "science", "concept_id": "science-force-motion"}
    ).json()
    seen = []
    while (reply := ask())["on_topic"]:
        assert reply["question"]["lesson_id"] == "science-force-motion"
        seen.append(reply["question"]["id"])
        http.post("/api/quiz/answer", json={
            "learner_id": learner, "question_id": seen[-1], "answer": reply["question"]["choices"][0], "attempt_id": str(uuid4()),
        }).raise_for_status()
        assert len(seen) < 9
    assert len(set(seen)) == len(seen) >= 3
    assert reply["question"]["lesson_id"] != "science-force-motion"
