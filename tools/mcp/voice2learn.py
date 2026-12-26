"""Optional stdio connector. Read only the two embedded Python seed modules."""
import json
import re
import sys
from pathlib import Path
from typing import Annotated, Literal

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
from pydantic import Field

# Resolve relative to this file even when launched from a desktop client.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
from app.db.curriculum_seed import CURRICULUM_CHAPTERS
from app.db.seed import ALL_LESSONS

server = MCPServer("Voice2Learn curriculum")
READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False,
                            idempotentHint=True, openWorldHint=False)
Subject = Literal["english", "mathematics", "science", "social_science"]
LESSONS = {lesson["id"]: lesson for lesson in ALL_LESSONS}
CHAPTERS = {c["lesson_id"]: c for c in CURRICULUM_CHAPTERS if c["lesson_id"]}


def words(text: str) -> set[str]:
    return set(re.findall(r"[^\W_]+", text.casefold()))


def reference(lesson_id: str) -> dict[str, object]:
    chapter = CHAPTERS[lesson_id]
    lesson = LESSONS[lesson_id]
    return {
        "lesson_id": lesson_id, "title": lesson["title"], "subject": lesson["subject_id"],
        "chapter_id": chapter["id"], "chapter": chapter["chapter_number"],
        "term": chapter["term"], "textbook_pages": chapter["textbook_pages"],
        "source": "backend/app/db/seed.py",
    }


def reading(lesson_id: str) -> dict[str, object]:
    content = LESSONS[lesson_id]["content"]
    return {field: content[field] for field in ("summary", "key_points", "vocabulary", "try_it")}


def index_entry(lesson_id: str) -> tuple[set[str], set[str]]:
    lesson = LESSONS[lesson_id]
    title = words(lesson["title"] + " " + lesson["topic"])
    body = words(json.dumps(list(reading(lesson_id).values()), ensure_ascii=False))
    # Only index full lesson material, since a chapter may have extra short summaries.
    return title, body | title | words(lesson["subject_name"])


INDEX = {key: index_entry(key) for key in LESSONS if key in CHAPTERS}


@server.tool(annotations=READ_ONLY)
def search_syllabus(query: Annotated[str, Field(min_length=1, max_length=160)],
                    subject: Subject | None = None,
                    limit: Annotated[int, Field(ge=1, le=24)] = 5) -> dict[str, object]:
    """Find bundled Class 6 lessons containing every keyword. Empty matches mean no result."""
    terms = words(query)
    if not terms:
        return {"matches": []}
    matches = [
        key for key, (_, body) in INDEX.items()
        if terms <= body and (subject is None or LESSONS[key]["subject_id"] == subject)
    ]
    matches.sort(key=lambda key: (-len(terms & INDEX[key][0]), key))
    return {"matches": [reference(key) for key in matches[:limit]]}


@server.tool(annotations=READ_ONLY)
def get_lesson(lesson_id: Annotated[str, Field(min_length=1, max_length=100)]) -> dict[str, object]:
    """Return one bundled full lesson by exact ID from search_syllabus. No quiz keys."""
    if lesson_id not in INDEX:
        return {"found": False}
    return {"found": True, **reference(lesson_id), "content": reading(lesson_id)}


@server.tool(annotations=READ_ONLY)
def check_curriculum_links() -> dict[str, object]:
    """Audit local chapter and lesson links only. Does not test speech or app availability."""
    broken = [
        chapter["id"] for chapter in CURRICULUM_CHAPTERS
        if chapter["lesson_id"] not in LESSONS
        or LESSONS[chapter["lesson_id"]]["subject_id"] != chapter["subject_id"]
    ]
    return {
        "chapters": len(CURRICULUM_CHAPTERS), "lessons": len(ALL_LESSONS),
        "broken_chapters": broken, "unlinked_lessons": sorted(LESSONS.keys() - CHAPTERS.keys()),
        "duplicate_lesson_ids": len(ALL_LESSONS) - len(LESSONS),
        "reused_links": sum(bool(c["lesson_id"]) for c in CURRICULUM_CHAPTERS) - len(CHAPTERS),
    }


if __name__ == "__main__":
    server.run(transport="stdio")
