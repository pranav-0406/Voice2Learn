"""Curriculum retrieval engine with transparent relevance scoring and context grounding.

Operates over SQLite curriculum tables:
- curriculum_concepts (title, summary, key_points_json)
- curriculum_chapters (title, description, subject_id)
- curriculum_subjects (id, name)
- lessons (topic, title, content_json)

This is word matching, not a language model and not a vector search. A question is answered
only when the lesson has the words that carry its meaning. "What time is the bus?" has "time" in
common with some lessons, but no lesson has "bus", so it is not answered.
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from typing import Any

from app.db.database import Database

# Standard English stop words to exclude from query term analysis
STOP_WORDS: frozenset[str] = frozenset({
    "a", "about", "above", "after", "again", "against", "all", "am", "an", "and",
    "any", "are", "aren't", "as", "at", "be", "because", "been", "before", "being",
    "below", "between", "both", "but", "by", "can", "can't", "cannot", "could",
    "couldn't", "did", "didn't", "do", "does", "doesn't", "doing", "don't", "down",
    "during", "each", "explain", "few", "for", "from", "further", "had", "hadn't",
    "has", "hasn't", "have", "haven't", "having", "he", "her", "here", "hers",
    "herself", "him", "himself", "his", "how", "i", "if", "in", "into", "is",
    "isn't", "it", "it's", "its", "itself", "just", "know", "let", "like", "me",
    "more", "most", "must", "my", "myself", "no", "nor", "not", "of", "off", "on",
    "once", "only", "or", "other", "ought", "our", "ours", "ourselves", "out",
    "over", "own", "same", "say", "saying", "she", "should", "shouldn't", "so",
    "some", "such", "tell", "than", "that", "that's", "the", "their", "theirs",
    "them", "themselves", "then", "there", "these", "they", "this", "those",
    "through", "to", "too", "under", "until", "up", "very", "was", "wasn't", "we",
    "were", "weren't", "what", "what's", "when", "where", "which", "while", "who",
    "whom", "why", "will", "with", "won't", "would", "wouldn't", "you", "your",
    "yours", "yourself", "yourselves",
})

# Words of a question that say how it is asked and not what it is about.
ASKING_WORDS: frozenset[str] = frozenset({
    "called", "define", "describe", "difference", "different", "example", "give", "happen",
    "happens", "kind", "kinds", "many", "mean", "meaning", "means", "much", "name", "need", "please",
    "question", "say", "says", "teach", "type", "types", "use", "used", "want", "work", "works",
})
# "In maths" chooses the subject. It is not something that a lesson has to mention.
SUBJECT_WORDS: frozenset[str] = frozenset({"english", "math", "mathematics", "maths", "science", "social", "studies"})
# These help to find the right lesson, but alone they ask for the clock: "What day is it?"
CLOCK_WORDS: frozenset[str] = frozenset({"date", "day", "days", "now", "time", "today", "tomorrow", "yesterday"})


# How much of the question's meaning a lesson must contain. Rare words carry more of it than
# common ones, and a word that is in no lesson carries the most.
MIN_MEANING_COVERED = 0.6


@dataclass(frozen=True)
class RetrievedCurriculumDoc:
    """A scored curriculum evidence unit for grounding RAG responses."""
    subject_id: str
    subject_name: str
    chapter_id: str
    chapter_title: str
    concept_id: str | None
    concept_title: str | None
    summary: str
    key_points: list[str] = field(default_factory=list)
    vocabulary: dict[str, str] = field(default_factory=dict)
    score: float = 0.0
    matched_terms: list[str] = field(default_factory=list)
    is_supported: bool = True

    @property
    def formatted_evidence(self) -> str:
        """Compact text representation for LLM prompt context."""
        parts = [
            f"Subject: {self.subject_name}",
            f"Chapter: {self.chapter_title}",
        ]
        if self.concept_title:
            parts.append(f"Concept: {self.concept_title}")
        parts.append(f"Summary: {self.summary}")
        if self.key_points:
            parts.append("Key Points: " + " | ".join(self.key_points[:4]))
        return "\n".join(parts)


def tokenize_query(query: str) -> list[str]:
    """Extract substantive, lowercased query terms excluding stop words."""
    cleaned = re.sub(r"[^\w\s-]", " ", query.lower())
    tokens = [t.strip() for t in cleaned.split() if len(t.strip()) > 1]
    substantive = [t for t in tokens if t not in STOP_WORDS]
    # Fallback to all tokens if every word was filtered as a stop word
    return substantive if substantive else tokens


def word_key(word: str) -> str:
    """One key for the forms of a word: "planets" and "planet", "evaporating" and "evaporation"."""
    for ending in ("ations", "ation", "ating", "ated", "ates", "ate", "ings", "ing", "ions", "ion", "ies", "es", "ed", "s", "y", "e"):
        if word.endswith(ending) and len(word) - len(ending) >= 4:
            return word[: -len(ending)]
    return word[:-1] if len(word) == 4 and word.endswith("s") and not word.endswith("ss") else word


def _keys(text: str) -> Counter[str]:
    return Counter(word_key(word) for word in re.findall(r"[a-z0-9]+", text.lower()))


class CurriculumRetriever:
    """Searches and scores SQLite curriculum concepts and lessons with multi-factor ranking."""

    def __init__(self, database: Database) -> None:
        self.database = database

    def retrieve(
        self,
        query: str,
        context: dict[str, Any] | None = None,
        subject_id: str | None = None,
        chapter_id: str | None = None,
        concept_id: str | None = None,
        limit: int = 3,
    ) -> list[RetrievedCurriculumDoc]:
        """Retrieve top curriculum evidence items ranked by relevance and contextual proximity."""
        ctx = context or {}
        substantive_tokens = tokenize_query(query)
        if not substantive_tokens:
            return []

        # Context-derived filters
        active_subject = subject_id or ctx.get("subject_id")
        active_chapter = chapter_id or ctx.get("chapter_id")
        active_concept = concept_id or ctx.get("concept_id")

        # Infer subject filter if explicitly mentioned in query
        q_lower = query.lower()
        if not active_subject:
            if "science" in q_lower:
                active_subject = "science"
            elif "math" in q_lower or "mathematics" in q_lower:
                active_subject = "mathematics"
            elif "english" in q_lower:
                active_subject = "english"
            elif "social" in q_lower or "history" in q_lower or "geography" in q_lower:
                active_subject = "social_science"

        # Weights come from every lesson, so a word means the same with and without a subject.
        all_docs = self._load_candidate_docs()
        words = [
            (_keys(f"{doc.concept_title or ''} {doc.chapter_title}"), _keys(" ".join([doc.summary, *doc.key_points])))
            for doc in all_docs
        ]
        weight = self._weights(title.keys() | body.keys() for title, body in words)
        asked = {word_key(token): token for token in substantive_tokens if token not in ASKING_WORDS | SUBJECT_WORDS}
        topic = {key for key, token in asked.items() if token not in CLOCK_WORDS}
        if not topic:
            return []

        def share(found: Iterable[str], of: Iterable[str]) -> float:
            return sum(weight(key) for key in found) / sum(weight(key) for key in of)

        scored_docs: list[RetrievedCurriculumDoc] = []
        for doc, (title, body) in zip(all_docs, words):
            if active_subject and doc.subject_id != active_subject:
                continue
            matched = [key for key in asked if key in title or key in body]
            if not matched:
                continue
            covered = share(topic.intersection(matched), topic)
            named = _keys(doc.concept_title or "").keys() - _keys(" ".join(STOP_WORDS)).keys()
            names_lesson = len(named) > 1 and named <= asked.keys()
            closeness = self._closeness(doc, active_concept, active_chapter, str(ctx.get("screen", "")))
            # Words found, words found in the title, and how often the lesson uses them.
            score = 10 * share(matched, asked) + 3 * share(title.keys() & asked.keys(), asked) + closeness
            score += 0.1 * min(5, sum(body[key] for key in matched))
            scored_docs.append(
                replace(
                    doc,
                    score=round(score, 2),
                    matched_terms=[asked[key] for key in matched],
                    is_supported=covered >= MIN_MEANING_COVERED or names_lesson,
                )
            )

        scored_docs.sort(key=lambda d: (d.is_supported, d.score), reverse=True)
        return scored_docs[:limit]

    @staticmethod
    def _weights(lessons: Iterable[set[str]]):
        """How much each word says about the topic: more when fewer lessons have it."""
        lessons = list(lessons)
        found_in = Counter(key for lesson in lessons for key in lesson)
        return lambda key: math.log((len(lessons) + 1) / (found_in[key] + 0.5))

    @staticmethod
    def _closeness(
        doc: RetrievedCurriculumDoc, active_concept: str | None, active_chapter: str | None, screen: str
    ) -> float:
        """Between equally good lessons, prefers the one that the learner is in."""
        if doc.concept_id and (doc.concept_id == active_concept or doc.concept_id in screen):
            return 2.0
        if doc.chapter_id == active_chapter or doc.chapter_id in screen:
            return 1.0
        return 0.0

    def _load_candidate_docs(self) -> list[RetrievedCurriculumDoc]:
        """Load curriculum concepts and chapter lessons from SQLite."""
        docs: list[RetrievedCurriculumDoc] = []
        with self.database.connection() as connection:
            # 1. Load concepts
            query = """
                SELECT
                    s.id as subject_id,
                    s.name as subject_name,
                    ch.id as chapter_id,
                    ch.title as chapter_title,
                    cp.id as concept_id,
                    cp.title as concept_title,
                    cp.summary as summary,
                    cp.key_points_json as key_points_json
                FROM curriculum_concepts cp
                JOIN curriculum_chapters ch ON cp.chapter_id = ch.id
                JOIN curriculum_subjects s ON ch.subject_id = s.id
            """
            rows = connection.execute(query).fetchall()
            for r in rows:
                try:
                    kps = json.loads(r["key_points_json"]) if r["key_points_json"] else []
                except Exception:
                    kps = []
                docs.append(
                    RetrievedCurriculumDoc(
                        subject_id=r["subject_id"],
                        subject_name=r["subject_name"],
                        chapter_id=r["chapter_id"],
                        chapter_title=r["chapter_title"],
                        concept_id=r["concept_id"],
                        concept_title=r["concept_title"],
                        summary=r["summary"],
                        key_points=kps,
                    )
                )

            # 2. Also load lessons that might contain extra vocabulary or facts
            lesson_query = """
                SELECT
                    l.id as lesson_id,
                    l.subject_id,
                    l.subject_name,
                    l.topic,
                    l.title,
                    l.content_json,
                    ch.id as chapter_id,
                    ch.title as chapter_title
                FROM lessons l
                LEFT JOIN curriculum_chapters ch ON ch.lesson_id = l.id
            """
            l_rows = connection.execute(lesson_query).fetchall()
            for lr in l_rows:
                try:
                    content = json.loads(lr["content_json"]) if lr["content_json"] else {}
                except Exception:
                    content = {}
                summary = content.get("summary") or lr["title"]
                key_points = content.get("key_points") or []
                vocab = content.get("vocabulary") or {}
                ch_id = lr["chapter_id"] or lr["lesson_id"]
                ch_title = lr["chapter_title"] or lr["topic"]
                docs.append(
                    RetrievedCurriculumDoc(
                        subject_id=lr["subject_id"],
                        subject_name=lr["subject_name"],
                        chapter_id=ch_id,
                        chapter_title=ch_title,
                        concept_id=None,
                        concept_title=lr["title"],
                        summary=summary,
                        key_points=key_points,
                        vocabulary=vocab,
                    )
                )

        return docs
