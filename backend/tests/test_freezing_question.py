"""Ice takes up more space than water, so "arrange more closely" was a wrong answer key."""

import json

from app.db.database import Database

OLD = ["They move less and arrange more closely", "They disappear", "They spread to fill all space"]
NEW = "They stop moving around freely"


def _stored(database: Database) -> tuple[list[str], list[str]]:
    with database.connection() as connection:
        row = connection.execute(
            "SELECT choices_json, accepted_answers_json FROM questions WHERE id = 'matter-freezing-particles'"
        ).fetchone()
    return json.loads(row[0]), json.loads(row[1])


def _store(database: Database, choices: list[str]) -> None:
    with database.connection() as connection:
        connection.execute(
            "UPDATE questions SET choices_json = ?, accepted_answers_json = ? WHERE id = 'matter-freezing-particles'",
            (json.dumps(choices), json.dumps([choices[0].lower()])),
        )


def test_a_new_database_has_the_corrected_answer(tmp_path) -> None:
    database = Database(tmp_path / "new.sqlite3")
    database.initialize()
    choices, accepted = _stored(database)
    assert choices[0] == NEW
    assert accepted == [NEW.lower()]


def test_an_older_database_is_corrected_when_it_is_opened(tmp_path) -> None:
    database = Database(tmp_path / "old.sqlite3")
    database.initialize()
    _store(database, OLD)
    database.initialize()
    choices, accepted = _stored(database)
    assert choices == [NEW, *OLD[1:]]
    assert accepted == [NEW.lower()]


def test_a_question_that_somebody_edited_is_left_alone(tmp_path) -> None:
    database = Database(tmp_path / "edited.sqlite3")
    database.initialize()
    edited = ["They slow down", "They disappear", "They grow"]
    _store(database, edited)
    database.initialize()
    assert _stored(database)[0] == edited
