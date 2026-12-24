"""Finds which places a request names, so an unclear one is asked about and never guessed."""

import re

NEGATION_PATTERN = re.compile(r"\b(?:not|never|don't|dont|do not|didn't|didnt)\b")

_SUBJECTS = {
    "Social Science": r"social(?: science| studies)?|history|geography|civics",
    "Mathematics": r"maths?|mathematics",
    "English": r"english",
    "Science": r"(?<!social )science",
}
_PAGES = {
    "your dashboard": r"dashboard|home|main (?:menu|page)",
    "the quiz": r"quiz|quizzes|test",
    "your progress": r"progress|scores?|stats",
    "signing out": r"(?:log|sign)(?: me)? ?out",
}
_PLACES = [
    (name, re.compile(rf"\b(?:{words})\b")) for name, words in {**_SUBJECTS, **_PAGES}.items()
]
_LESSON = re.compile(r"\blessons?\b")
_RETRY = re.compile(r"\btry (?:\w+ )?again\b|\bretry\b|\breload\b")


def places_in(text: str) -> set[str]:
    """The subjects and pages named in lower-case text."""
    return {name for name, pattern in _PLACES if pattern.search(text)}


def unclear_navigation(text: str) -> str | None:
    """A reply for a request that refuses a place or names two of them, otherwise None."""
    lowered = text.casefold().replace("’", "'")
    if NEGATION_PATTERN.search(lowered) and (
        places_in(lowered) or _LESSON.search(lowered) or _RETRY.search(lowered)
    ):
        return "Okay, I stayed on this page. Tell me what you would like to do."

    named = []
    for part in re.split(r"\b(?:or|and|then)\b|[,;]", lowered):
        places = places_in(part)
        # "Maths and open the lesson" is one request, but "lesson or quiz" is two.
        if not places and _LESSON.search(part):
            places = {"a lesson"}
        if places:
            named.append(places)
    subjects = set(_SUBJECTS)
    if any(places & subjects for places in named):
        named = [places for places in named if places != {"a lesson"}]
    for index, first in enumerate(named):
        for second in named[index + 1:]:
            if not first <= second and not second <= first:
                one, two = " ".join(sorted(first - second)), " ".join(sorted(second - first))
                return f"I heard both {one} and {two}. Which one would you like?"
    return None
