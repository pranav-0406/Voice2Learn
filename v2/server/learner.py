"""What the app remembers about each learner, and how it estimates what they know.

The estimate is Bayesian Knowledge Tracing (Corbett and Anderson, 1995), one skill per lesson.
After each answer it asks: how likely is this answer if they know the topic, and if they do not?
The starting values below are assumptions chosen for three-choice questions. They have not been
fitted to real learners, because there is no such data yet.
"""

from __future__ import annotations

from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3

KNOWN_AT_START = 0.30
LEARNED_EACH_TIME = 0.12
# kind of evidence: (chance of being right without knowing it, chance of being wrong despite knowing it)
EVIDENCE = {
    "answer": (1 / 3, 0.10),
    "answer_after_hint": (0.50, 0.10),
    "teach_back": (0.20, 0.30),
}
WEAK_BELOW = 0.60
STRONG_FROM = 0.85
ENOUGH_FOR_TOPIC = 3
ENOUGH_FOR_SUBJECT = 4


def update(known: float, right: bool, kind: str) -> float:
    guess, slip = EVIDENCE[kind]
    if right:
        seen = known * (1 - slip) / (known * (1 - slip) + (1 - known) * guess)
    else:
        seen = known * slip / (known * slip + (1 - known) * (1 - guess))
    return seen + (1 - seen) * LEARNED_EACH_TIME


@dataclass(frozen=True)
class Topic:
    lesson_id: str
    known: float
    answers: int

    @property
    def level(self) -> str:
        if self.answers < ENOUGH_FOR_TOPIC:
            return "not enough answers yet"
        if self.known < WEAK_BELOW:
            return "needs practice"
        return "strong" if self.known >= STRONG_FROM else "getting there"


@dataclass(frozen=True)
class Subject:
    subject: str
    known: float | None
    answers: int
    topics: tuple[Topic, ...]

    @property
    def level(self) -> str:
        if self.known is None or self.answers < ENOUGH_FOR_SUBJECT:
            return "not enough answers yet"
        if self.known < WEAK_BELOW:
            return "needs practice"
        return "strong" if self.known >= STRONG_FROM else "getting there"


def trace(rows: list[tuple[str, bool, str]]) -> dict[str, Topic]:
    """Replays the evidence in order. Each row is (lesson, right, kind)."""
    known: dict[str, float] = {}
    count: dict[str, int] = {}
    for lesson_id, right, kind in rows:
        known[lesson_id] = update(known.get(lesson_id, KNOWN_AT_START), right, kind)
        count[lesson_id] = count.get(lesson_id, 0) + 1
    return {lesson_id: Topic(lesson_id, known[lesson_id], count[lesson_id]) for lesson_id in known}


def by_subject(topics: dict[str, Topic], lessons: dict[str, dict]) -> list[Subject]:
    """Rolls topics up. A topic with more answers counts for more, up to a limit."""
    result = []
    for subject in dict.fromkeys(lesson["subject"] for lesson in lessons.values()):
        mine = tuple(topic for lesson_id, topic in topics.items() if lessons.get(lesson_id, {}).get("subject") == subject)
        weight = sum(min(topic.answers, 5) for topic in mine)
        known = sum(topic.known * min(topic.answers, 5) for topic in mine) / weight if weight else None
        result.append(Subject(subject, known, sum(topic.answers for topic in mine), mine))
    return result


def weakest(subjects: list[Subject]) -> Subject | None:
    """The subject to work on, or None while there is too little evidence to say."""
    measured = [subject for subject in subjects if subject.known is not None and subject.answers >= ENOUGH_FOR_SUBJECT]
    weak = [subject for subject in measured if subject.known < WEAK_BELOW]
    return min(weak, key=lambda subject: subject.known) if weak else None


class Store:
    def __init__(self, path: Path | str) -> None:
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.execute("PRAGMA foreign_keys = ON")
        self._db.executescript("""
            CREATE TABLE IF NOT EXISTS learner (
                id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE COLLATE NOCASE,
                lesson_id TEXT, part INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS evidence (
                id INTEGER PRIMARY KEY, learner_id INTEGER NOT NULL REFERENCES learner(id) ON DELETE CASCADE,
                lesson_id TEXT NOT NULL, question TEXT, given TEXT, right INTEGER NOT NULL, kind TEXT NOT NULL, at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS setting (
                learner_id INTEGER NOT NULL REFERENCES learner(id) ON DELETE CASCADE,
                name TEXT NOT NULL, value TEXT NOT NULL, PRIMARY KEY (learner_id, name));
            CREATE TABLE IF NOT EXISTS app (name TEXT PRIMARY KEY, value TEXT NOT NULL);
        """)

    def script(self, sql: str) -> None:
        self._db.executescript(sql)

    def run(self, sql: str, values: tuple = ()) -> list[tuple]:
        with self._db, closing(self._db.execute(sql, values)) as cursor:
            return cursor.fetchall()

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat(timespec="seconds")

    def learners(self) -> list[dict]:
        rows = self.run("""SELECT l.id, l.name, l.lesson_id, l.part, COUNT(e.id), MAX(e.at) FROM learner l
                            LEFT JOIN evidence e ON e.learner_id = l.id GROUP BY l.id ORDER BY l.name""")
        return [dict(zip(("id", "name", "lesson_id", "part", "answers", "last_answer"), row)) for row in rows]

    def learner(self, learner_id: int) -> dict | None:
        return next((person for person in self.learners() if person["id"] == learner_id), None)

    def add(self, name: str) -> int:
        """Returns the learner with this name, and creates them the first time."""
        self.run("INSERT OR IGNORE INTO learner (name, created_at) VALUES (?, ?)", (name, self._now()))
        return self.run("SELECT id FROM learner WHERE name = ?", (name,))[0][0]

    def remove(self, learner_id: int) -> bool:
        found = self.learner(learner_id) is not None
        self.run("DELETE FROM learner WHERE id = ?", (learner_id,))
        return found

    def remember_place(self, learner_id: int, lesson_id: str, part: int) -> None:
        self.run("UPDATE learner SET lesson_id = ?, part = ? WHERE id = ?", (lesson_id, part, learner_id))

    def settings(self, learner_id: int) -> dict:
        return {name: json.loads(value) for name, value in self.run("SELECT name, value FROM setting WHERE learner_id = ?", (learner_id,))}

    def set(self, learner_id: int, name: str, value: object) -> None:
        self.run("INSERT OR REPLACE INTO setting (learner_id, name, value) VALUES (?, ?, ?)", (learner_id, name, json.dumps(value)))

    def kept(self, name: str) -> object:
        """Something the app itself remembers, such as a choice that is not about one learner."""
        row = self.run("SELECT value FROM app WHERE name = ?", (name,))
        return json.loads(row[0][0]) if row else None

    def keep(self, name: str, value: object) -> None:
        self.run("INSERT OR REPLACE INTO app (name, value) VALUES (?, ?)", (name, json.dumps(value)))

    def take_back(self, learner_id: int, question: str) -> None:
        """Removes the newest answer to a question, because the app misheard it."""
        self.run("DELETE FROM evidence WHERE id = (SELECT MAX(id) FROM evidence WHERE learner_id = ? AND question = ?)", (learner_id, question))

    def record(self, learner_id: int, lesson_id: str, right: bool, kind: str, question: str = "", given: str = "") -> None:
        self.run("INSERT INTO evidence (learner_id, lesson_id, question, given, right, kind, at) VALUES (?,?,?,?,?,?,?)",
                  (learner_id, lesson_id, question, given, int(right), kind, self._now()))

    def evidence(self, learner_id: int) -> list[dict]:
        rows = self.run("SELECT lesson_id, question, given, right, kind, at FROM evidence WHERE learner_id = ? ORDER BY id", (learner_id,))
        return [dict(zip(("lesson_id", "question", "given", "right", "kind", "at"), row)) | {"right": bool(row[3])} for row in rows]

    def topics(self, learner_id: int) -> dict[str, Topic]:
        return trace([(row["lesson_id"], row["right"], row["kind"]) for row in self.evidence(learner_id)])
