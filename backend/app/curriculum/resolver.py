"""Curriculum Entity Resolver for Tamil Nadu Class 6 (English-medium).

Resolves natural language references (e.g., "Science Unit 2", "Math Chapter 1",
"Force and Motion") against real SQLite curriculum records.

Guarantees:
- Never defaults to an unrelated lesson (such as States of Matter) when a unit is requested.
- If a requested unit does not exist, explicitly returns an error detailing available units.
- Supports subject aliases, word numbers ("unit two"), and topic keyword lookups.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from app.db.database import Database

# Subject normalization aliases
SUBJECT_ALIASES: dict[str, str] = {
    "science": "science",
    "sci": "science",
    "math": "mathematics",
    "maths": "mathematics",
    "mathematics": "mathematics",
    "english": "english",
    "eng": "english",
    "social": "social_science",
    "social science": "social_science",
    "social_science": "social_science",
    "social studies": "social_science",
    "history": "social_science",
    "geography": "social_science",
    "civics": "social_science",
}

# Number words mapping for spoken numbers
WORD_TO_NUMBER: dict[str, int] = {
    "1": 1, "one": 1, "first": 1, "1st": 1,
    "2": 2, "two": 2, "second": 2, "2nd": 2,
    "3": 3, "three": 3, "third": 3, "3rd": 3,
    "4": 4, "four": 4, "fourth": 4, "4th": 4,
    "5": 5, "five": 5, "fifth": 5, "5th": 5,
    "6": 6, "six": 6, "sixth": 6, "6th": 6,
    "7": 7, "seven": 7, "seventh": 7, "7th": 7,
    "8": 8, "eight": 8, "eighth": 8, "8th": 8,
    "9": 9, "nine": 9, "ninth": 9, "9th": 9,
    # Beyond the last chapter. Without these, "chapter ten" would open chapter 1.
    "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
    "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20,
}

# Regex to detect unit/chapter mentions (e.g. "unit 2", "chapter two", "lesson 1", "unit #3")
UNIT_PATTERN = re.compile(
    r"\b(?:unit|chapter|lesson)\s*(?:#|no\.?|number)?\s*([a-z0-9]+)\b",
    re.IGNORECASE,
)
# "the second chapter"
ORDINAL_PATTERN = re.compile(
    r"\b(first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|\d+(?:st|nd|rd|th)) (?:unit|chapter|lesson)\b"
)
# Social Science chapters are named "Geography Unit 1", and numbered 1 to 8 as a whole.
STRAND_PATTERN = re.compile(r"\b(history|geography|civics)\b")
TITLE_FILLERS = {"the", "a", "of", "and", "to", "in", "is", "what", "an", "introduction", "world", "around", "us"}


def topic_of(title: str) -> str:
    """The topic in a chapter title: "Unit 2: Force and Motion" gives "force and motion"."""
    topic = title.split(":", 1)[-1].casefold().replace("&", " and ")
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", topic).split())


@dataclass(frozen=True)
class ResolvedCurriculum:
    """Structured resolution of a requested curriculum entity."""
    found: bool
    subject_id: str | None = None
    subject_name: str | None = None
    chapter_id: str | None = None
    chapter_title: str | None = None
    chapter_number: int | None = None
    description: str | None = None
    concept_count: int = 0
    first_concept_id: str | None = None
    first_concept_title: str | None = None
    concept_id: str | None = None
    lesson_id: str | None = None
    target_url: str | None = None
    error: str | None = None
    available_units: int = 0


class CurriculumResolver:
    """Resolves subject and chapter/unit requests against SQLite curriculum data."""

    def __init__(self, database: Database) -> None:
        self.database = database

    def resolve(
        self,
        query: str | None = None,
        subject: str | None = None,
        unit_number: int | None = None,
        term: int = 1,
    ) -> ResolvedCurriculum:
        """Resolve a curriculum entity from explicit parameters or natural query text."""
        target_subject = self._normalize_subject(subject) if subject else None
        target_unit = unit_number

        # If natural query is provided, extract subject and unit number
        if query:
            extracted_sub, extracted_unit = self.extract_entities(query)
            if not target_subject:
                target_subject = extracted_sub
            if target_unit is None:
                target_unit = extracted_unit

        # Case 1: Neither subject nor query provided
        if not target_subject and not query:
            return ResolvedCurriculum(
                found=False,
                error="Please specify a subject (Science, Mathematics, English, or Social Science).",
            )

        # Case 2: Subject is identified
        if target_subject:
            subj_meta = self.database.get_curriculum_subject(target_subject)
            if not subj_meta:
                return ResolvedCurriculum(
                    found=False,
                    error=f"Subject '{target_subject}' does not exist in the curriculum.",
                )

            chapters = self.database.get_chapters_by_term(target_subject, term)
            total_units = len(chapters)

            strand = STRAND_PATTERN.search(query.lower()) if query else None
            if strand and target_subject == "social_science":
                prefix = f"{strand[1]} unit "
                units = [c for c in chapters if c["title"].casefold().startswith(prefix)]
                wanted = f"{prefix}{target_unit or 1}:"
                match = next((c for c in units if c["title"].casefold().startswith(wanted)), None)
                if not match:
                    return ResolvedCurriculum(
                        found=False,
                        subject_id=target_subject,
                        subject_name=subj_meta["name"],
                        available_units=len(units),
                        error=f"{strand[1].title()} has {len(units)} units. Unit {target_unit} does not exist.",
                    )
                return self._build_resolved_chapter(subj_meta, self.database.get_chapter(match["id"]))

            # If unit number is specified:
            if target_unit is not None:
                chapter = self.database.get_chapter_by_unit(target_subject, target_unit, term)
                if not chapter:
                    return ResolvedCurriculum(
                        found=False,
                        subject_id=target_subject,
                        subject_name=subj_meta["name"],
                        available_units=total_units,
                        error=(
                            f"{subj_meta['name']} has {total_units} units in Term {term}. "
                            f"Unit {target_unit} does not exist."
                        ),
                    )
                return self._build_resolved_chapter(subj_meta, chapter)

            # If no unit number specified, check if query matches a chapter title/topic
            if query:
                matched_chap = self.database.find_chapter_by_title(
                    query, target_subject
                ) or self._chapter_by_topic(query, chapters, any_word=True)
                if matched_chap:
                    return self._build_resolved_chapter(subj_meta, matched_chap)

            # Subject only requested (e.g. "Open Science"): navigate to first unit
            if chapters:
                first_chap = self.database.get_chapter(chapters[0]["id"])
                if first_chap:
                    return self._build_resolved_chapter(subj_meta, first_chap)

            return ResolvedCurriculum(
                found=False,
                subject_id=target_subject,
                subject_name=subj_meta["name"],
                error=f"No chapters found for {subj_meta['name']} in Term {term}.",
            )

        # Case 3: Query without explicit subject - try title match across all subjects
        if query:
            matched_chap = self.database.find_chapter_by_title(query) or self._chapter_by_topic(
                query,
                [
                    chapter
                    for subject_id in ("science", "mathematics", "english", "social_science")
                    for chapter in self.database.get_chapters_by_term(subject_id, term)
                ],
            )
            if matched_chap:
                subj_meta = self.database.get_curriculum_subject(matched_chap["subject_id"])
                if subj_meta:
                    return self._build_resolved_chapter(subj_meta, matched_chap)

        return ResolvedCurriculum(
            found=False,
            error="Could not identify the requested subject or unit in our Class 6 curriculum.",
        )

    def _chapter_by_topic(
        self, query: str, chapters: list[dict[str, Any]], any_word: bool = False
    ) -> dict[str, Any] | None:
        """The one chapter whose whole topic is in the request, or with any_word, part of it."""
        spoken = topic_of(query)
        found = [c for c in chapters if f" {topic_of(c['title'])} " in f" {spoken} "]
        if not found and any_word:
            words = set(spoken.split()) - TITLE_FILLERS
            hits = [(len(words & set(topic_of(c["title"]).split())), c) for c in chapters]
            most = max((count for count, _ in hits), default=0)
            found = [c for count, c in hits if count == most] if most else []
        return self.database.get_chapter(found[0]["id"]) if len(found) == 1 else None

    def _build_resolved_chapter(
        self, subj_meta: dict[str, Any], chapter: dict[str, Any]
    ) -> ResolvedCurriculum:
        """Construct the resolved payload with correct deep-link URL."""
        concepts = chapter.get("concepts", [])
        first_concept_id: str | None = None
        first_concept_title: str | None = None
        target_url: str

        if concepts:
            first_concept = concepts[0]
            first_concept_id = first_concept["id"]
            first_concept_title = first_concept["title"]
            target_url = f"/concept/{first_concept_id}"
        elif chapter.get("lesson_id"):
            target_url = f"/lesson/{chapter['lesson_id']}"
        else:
            target_url = f"/dashboard?subject={subj_meta['id']}"

        return ResolvedCurriculum(
            found=True,
            subject_id=subj_meta["id"],
            subject_name=subj_meta["name"],
            chapter_id=chapter["id"],
            chapter_title=chapter["title"],
            chapter_number=chapter["chapter_number"],
            description=chapter.get("description"),
            concept_count=len(concepts),
            first_concept_id=first_concept_id,
            first_concept_title=first_concept_title,
            concept_id=first_concept_id,
            lesson_id=chapter.get("lesson_id"),
            target_url=target_url,
        )

    def _normalize_subject(self, subject: str) -> str | None:
        """Map text to recognized subject id."""
        cleaned = subject.strip().lower()
        return SUBJECT_ALIASES.get(cleaned)

    def extract_entities(self, query: str) -> tuple[str | None, int | None]:
        """Extract subject and unit/chapter number from natural language input."""
        q_lower = query.lower()

        # 1. Extract subject
        subject: str | None = None
        # Check longer phrases first ("social science" before "social")
        for alias, sub_id in sorted(SUBJECT_ALIASES.items(), key=lambda x: len(x[0]), reverse=True):
            if re.search(r"\b" + re.escape(alias) + r"\b", q_lower):
                subject = sub_id
                break

        # 2. Extract unit/chapter number
        unit_number: int | None = None
        unit_match = UNIT_PATTERN.search(q_lower)
        if unit_match:
            num_token = unit_match.group(1).lower()
            if num_token in WORD_TO_NUMBER:
                unit_number = WORD_TO_NUMBER[num_token]
            elif num_token.isdigit():
                unit_number = int(num_token)
        ordinal = ORDINAL_PATTERN.search(q_lower)
        if unit_number is None and ordinal:
            token = ordinal[1]
            unit_number = WORD_TO_NUMBER.get(token) or int(re.sub(r"\D", "", token))

        return subject, unit_number
