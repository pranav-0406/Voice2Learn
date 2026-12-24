"""The browser's answer tests use a copy of every seeded question's choices. It must stay current."""

import json
from pathlib import Path

from app.db.database import Database, initialize_database

COPY = Path(__file__).resolve().parents[2] / "frontend" / "e2e" / "seeded-choices.json"


def test_browser_copy_matches_the_seeded_questions(tmp_path) -> None:
    path = tmp_path / "seeds.sqlite3"
    initialize_database(path)
    with Database(path).connection() as connection:
        rows = connection.execute("SELECT choices_json FROM questions").fetchall()
    seeded = {json.dumps(json.loads(row[0])) for row in rows}
    copied = {json.dumps(choices) for choices in json.loads(COPY.read_text(encoding="utf-8"))}
    assert seeded == copied
