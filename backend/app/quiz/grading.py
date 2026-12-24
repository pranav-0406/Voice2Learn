"""Which words count as which answer. Letters and positions never do."""

import json
import unicodedata
from typing import Any

MAX_ANSWER_LENGTH = 200


def same_answer(text: str) -> str:
    """Two answers are the same when this is equal. Case and spacing do not matter."""
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


def _texts(stored: str) -> list[str]:
    try:
        texts = json.loads(stored)
    except (TypeError, ValueError):
        return []
    is_usable = isinstance(texts, list) and all(
        isinstance(text, str) and text.strip() and len(text) <= MAX_ANSWER_LENGTH for text in texts
    )
    return texts if is_usable else []


def options_of(question: Any) -> list[str]:
    """The options of a stored question in their written order, or none if it cannot be marked fairly.

    Every option must be different when marked, and the answer key must name at least one of them.
    A learner could otherwise give the right answer and be told that it is wrong.
    """
    options = _texts(question["choices_json"])
    marked = {same_answer(option) for option in options}
    if len(options) < 2 or len(marked) < len(options) or not marked & accepted_by(question):
        return []
    return options


def accepted_by(question: Any) -> set[str]:
    return {same_answer(text) for text in _texts(question["accepted_answers_json"])}


def right_option(question: Any) -> str:
    """The right option in the words that were on the screen."""
    accepted = accepted_by(question)
    shown = [option for option in options_of(question) if same_answer(option) in accepted]
    return (shown or _texts(question["accepted_answers_json"]) or [""])[0]
