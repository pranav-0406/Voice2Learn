"""The chapters of the curriculum, and the words that belong to only one of them."""

from app.curriculum.resolver import SUBJECT_ALIASES, topic_of
from app.db.database import Database
from app.voice.meaning import Topic, topics_from


def curriculum_topics(database: Database) -> tuple[Topic, ...]:
    chapters = []
    for subject in dict.fromkeys(SUBJECT_ALIASES.values()):
        for chapter in database.get_chapters_by_term(subject, 1):
            concepts = (database.get_chapter(chapter["id"]) or {}).get("concepts", [])
            text = " ".join(" ".join([concept["summary"] or "", *(concept["key_points"] or [])]) for concept in concepts)
            chapters.append(
                (subject, chapter["chapter_number"], topic_of(chapter["title"]), [c["title"] for c in concepts], text)
            )
    return topics_from(chapters)
