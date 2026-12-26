"""Finding a full lesson from a request such as "full lesson science chapter 4".

A chapter can have a short summary (`/concept/...`) and one full lesson (`/lesson/...`). A learner
who names only a topic gets the summary. This module is for the learner who asks for the full one.

Nothing here builds an address from what was said. The words only choose between chapters that are
in the database, and the lesson id comes from there.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.curriculum.resolver import CurriculumResolver, TITLE_FILLERS, topic_of
from app.db.curriculum_seed import SUMMARY_ONLY_CONCEPTS
from app.db.database import Database
from app.voice.meaning import stem

SUBJECTS = ("science", "mathematics", "english", "social_science")
MOST_NAMED = 4

# What a learner says around the name of a lesson. More than one other word means something else.
_AROUND = frozenset(
    "the a an one on about of for in to and or no not i i'm i'd mean meant want wanted would like is it it's that this please ok okay "
    "yes sorry open show give me take go let us lesson lessons chapter unit full long short summary version called named number um uh "
    "science maths math mathematics english social history geography civics".split()
)
_PLACES = {
    "first": 0, "1": 0, "one": 0, "second": 1, "2": 1, "two": 1, "third": 2, "3": 2, "three": 2, "fourth": 3, "4": 3, "four": 3, "last": -1,
}
_PLACE = re.compile(rf"(?:no )?(?:i (?:want|mean|meant) )?(?:the |number |option )*({'|'.join(_PLACES)})(?: (?:one|lesson))?(?: please)?")


@dataclass(frozen=True)
class LessonReply:
    message: str
    url: str | None = None
    choices: tuple[str, ...] = ()  # Chapter ids in the order named, or a summary and its chapter.


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", text.casefold())


def _name(chapter: dict) -> str:
    """"The World of Plants" from "Unit 4: The World of Plants"."""
    return str(chapter["title"]).split(":", 1)[-1].strip(" ?")


class LessonChooser:
    def __init__(self, database: Database, resolver: CurriculumResolver) -> None:
        self.database = database
        self.resolver = resolver

    # --- Asked for by name --------------------------------------------------------------------

    def open_full(self, request: str, screen: str) -> LessonReply:
        """`request` starts with "full lesson" and may go on with a subject, a chapter or a topic."""
        rest = request.removeprefix("full lesson").strip()
        place, _, topic = rest.partition(" about ") if " about " in f" {rest}" else (rest, "", "")
        if rest.startswith("about "):
            place, topic = "", rest.removeprefix("about ")
        if not rest:
            return self._full_of_screen(screen)
        if concept := self._summary_only(topic):
            return self._only_summary(concept, screen)
        subject, number = self.resolver.extract_entities(place)
        if number is not None:
            subject = subject or self._subject_of(screen)
            if not subject:
                return LessonReply("Which subject? Say, for example, full lesson science chapter 2.")
            named = place if self.resolver.extract_entities(place)[0] else f"{subject} {place}"
            resolved = self.resolver.resolve(query=named)
            if not resolved.found or not resolved.chapter_id:
                return LessonReply(resolved.error or "I could not find that chapter.")
            if re.search(r"\band\b", topic):
                # "Plants and animals" names two lessons, and "force and motion" one.
                several, _ = self._matching(topic, self._chapters(None, ""))
                if len(several) > 1 and resolved.chapter_id in {c["id"] for c in several}:
                    return self._ask(several)
            return self._open(self.database.get_chapter(resolved.chapter_id))
        chapters = self._chapters(subject, place)
        if topic:
            return self._by_words(topic, chapters)
        return self._ask(chapters)

    def open_short(self, request: str, screen: str) -> LessonReply:
        """The summary of the chapter whose full lesson is open."""
        chapter = self._chapter_on(screen)
        if not chapter:
            return LessonReply("Which topic? Say, for example, open plants.")
        if not chapter["concepts"]:
            return LessonReply("This topic has only the full lesson. Say read lesson to hear it.")
        first = chapter["concepts"][0]
        if screen == f"/concept/{first['id']}" or any(screen == f"/concept/{c['id']}" for c in chapter["concepts"]):
            return LessonReply("This is the short lesson. Say full lesson to open the longer one.")
        return LessonReply(f"This is the short lesson on {_name(chapter)}.", f"/concept/{first['id']}")

    # --- Answering "Which one?" ---------------------------------------------------------------

    @staticmethod
    def is_place(said: str) -> bool:
        """"The second one"."""
        return _PLACE.fullmatch(" ".join(_words(said))) is not None

    def choose(self, said: str, offered: list[str]) -> LessonReply | None:
        """The lesson that the learner picks from those just named, or None for something else."""
        words = " ".join(_words(said))
        if re.fullmatch(r"(?:no|none|neither|nothing)(?: of (?:them|these|those))?(?: thanks| thank you)?", words):
            return LessonReply("Okay, I opened nothing.")
        concept = self.database.get_concept(offered[0]) if offered else None
        if concept:
            if re.search(r"\b(?:short|shorter|summary|first)\b", words):
                return LessonReply(f"This is the short lesson on {concept['title']}.", f"/concept/{concept['id']}")
            if re.search(r"\b(?:full|long|longer|second|other|chapter)\b", words):
                return self._open(self.database.get_chapter(str(concept["chapter_id"])))
        chapters = [chapter for chapter_id in offered if (chapter := self.database.get_chapter(chapter_id))]
        if not chapters:
            return None
        if match := _PLACE.fullmatch(words):
            place = _PLACES[match[1]]
            return self._open(chapters[place]) if place < min(len(chapters), MOST_NAMED) else self._ask(chapters)
        # A name from another subject is a correction, and is as good as one of those offered.
        for candidates in (chapters, self._chapters(None, "")):
            hits, unknown = self._matching(said, candidates)
            if hits and unknown <= 1:
                return self._open(hits[0]) if len(hits) == 1 else self._ask(hits)
        return None

    # --- Helpers ------------------------------------------------------------------------------

    def _chapters(self, subject: str | None, place: str) -> list[dict]:
        chapters = [c for s in ([subject] if subject else SUBJECTS) for c in self.database.get_chapters_by_term(s, 1)]
        strand = re.search(r"\b(history|geography|civics)\b", place)
        if strand:
            chapters = [c for c in chapters if str(c["title"]).casefold().startswith(strand[1])]
        return chapters

    def _matching(self, said: str, chapters: list[dict]) -> tuple[list[dict], int]:
        """The chapters that share the most words with what was said, and how many words fit none."""
        spoken = {stem(word) for word in _words(said)}
        titles = [{stem(word) for word in topic_of(str(c["title"])).split()} for c in chapters]
        telling = [title - {stem(word) for word in TITLE_FILLERS} or title for title in titles]
        counts = [(len(spoken & title), index) for index, title in enumerate(telling)]
        most = max((count for count, _ in counts), default=0)
        if most == 0:
            # "The world of" fits plants and animals.
            shared = {stem("world"), stem("introduction")} & spoken
            hits = [c for c, title in zip(chapters, titles) if shared & title]
        else:
            hits = [chapters[index] for count, index in counts if count == most]
        known = {word for title in titles for word in title} | {stem(word) for word in _AROUND}
        return hits, len(spoken - known)

    def _by_words(self, topic: str, chapters: list[dict]) -> LessonReply:
        hits, _ = self._matching(topic, chapters)
        if len(hits) == 1:
            return self._open(hits[0])
        if hits:
            return self._ask(hits)
        return LessonReply("I could not find a lesson on that. Say show chapters to hear what there is.")

    def _ask(self, chapters: list[dict]) -> LessonReply:
        chapters = [c for c in chapters if c["lesson_id"]]
        if len(chapters) == 1:
            return self._open(chapters[0])
        names = [_name(c) for c in chapters[:MOST_NAMED]]
        if len(chapters) > MOST_NAMED:
            listed = ", ".join(names)
            return LessonReply(
                f"Which full lesson? Some are {listed}. Say a name, or cancel.", choices=tuple(str(c["id"]) for c in chapters)
            )
        return LessonReply(
            f"Which full lesson? {', '.join(names[:-1])}, or {names[-1]}? Say a name, or cancel.",
            choices=tuple(str(c["id"]) for c in chapters),
        )

    def _open(self, chapter: dict | None) -> LessonReply:
        lesson = self.database.get_lesson(str(chapter["lesson_id"])) if chapter and chapter["lesson_id"] else None
        if not chapter or not lesson:
            return LessonReply("There is no full lesson for that chapter. Say its name to open the short one.")
        return LessonReply(f"This is the full lesson on {str(lesson['title']).rstrip('?')}. Say read lesson to hear it.", f"/lesson/{lesson['id']}")

    def _chapter_on(self, screen: str) -> dict | None:
        path = screen.partition("?")[0]
        if path.startswith("/lesson/"):
            place = self.database.chapter_of_lesson(path.removeprefix("/lesson/"))
            return self.database.get_chapter(str(place["chapter_id"])) if place else None
        if path.startswith("/concept/"):
            concept = self.database.get_concept(path.removeprefix("/concept/"))
            return self.database.get_chapter(str(concept["chapter_id"])) if concept else None
        return None

    def _subject_of(self, screen: str) -> str | None:
        chapter = self._chapter_on(screen)
        if chapter:
            return str(chapter["subject_id"])
        subject = re.search(r"[?&]subject=(\w+)", screen)
        return subject[1] if subject and subject[1] in SUBJECTS else None

    def _full_of_screen(self, screen: str) -> LessonReply:
        path = screen.partition("?")[0]
        if path.startswith("/lesson/"):
            return LessonReply("This is the full lesson. Say read lesson to hear it.")
        if path.startswith("/concept/") and (concept := self.database.get_concept(path.removeprefix("/concept/"))):
            if concept["id"] in SUMMARY_ONLY_CONCEPTS:
                return self._only_summary(concept, screen)
        chapter = self._chapter_on(screen)
        if chapter:
            return self._open(chapter)
        subject = self._subject_of(screen)
        if subject:
            return self._ask(self._chapters(subject, ""))
        return LessonReply("Full lesson on what? Say, for example, full lesson on plants.")

    def _summary_only(self, topic: str) -> dict | None:
        """An idea that no full lesson covers, such as prepositions."""
        spoken = {stem(word) for word in _words(topic)}
        for concept_id in SUMMARY_ONLY_CONCEPTS:
            concept = self.database.get_concept(concept_id)
            chapter = self.database.get_chapter(str(concept["chapter_id"])) if concept else None
            if not concept or not chapter:
                continue
            names = {stem(w) for w in _words(str(concept["title"])) if len(w) > 3}
            names -= {stem(w) for w in _words(str(chapter["title"]))}
            if spoken & names:
                return concept
        return None

    def _only_summary(self, concept: dict, screen: str) -> LessonReply:
        chapter = self.database.get_chapter(str(concept["chapter_id"]))
        other = _name(chapter) if chapter else ""
        is_open = screen.partition("?")[0] == f"/concept/{concept['id']}"
        here = "Say read lesson to hear it" if is_open else "Say short lesson to open that"
        return LessonReply(
            f"{concept['title']} has only a short lesson. {here}, "
            f"or full lesson to open the one on {other}.",
            choices=(str(concept["id"]), str(chapter["id"])) if chapter else (),
        )
