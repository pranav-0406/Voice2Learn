"""The order in which one learner sees the options of one question.

In the seeded questions the right answer is B or C in 69 of 77, so a fixed order can be
guessed without reading. Each option therefore gets a rank from a hash of the learner, the
question and the option's own words, and the options are shown in rank order.

Three things follow, and nothing has to be stored:

- The order is the same after a reload, in a second tab and after a restart.
- It does not depend on the order in the question bank, so it carries no trace of it.
- An answer is sent and graded as the option's words, never as a letter. A page that shows an
  older order can therefore not be graded against a newer one.

Some options only make sense where they are, such as "All of the above". Those questions keep
the order they were written in. When in doubt a question is left alone: a missed shuffle costs
a little guessing, and a wrong one changes what the question means.
"""

import hashlib
import json
import re

# Changing this gives every learner a new order for questions they have not answered.
_ORDER_VERSION = "option-order-1"

_LETTER = (
    # "Vitamin B", "A and C", "(b)". A leading "A" is an article in "A pendulum swinging", and
    # "R.K. Narayan" holds initials.
    r"(?<![\w.'’°])[B-H](?![\w.'’])"
    r"|(?<![\w.'’])A(?=\s*(?:$|[,/)&;+]|(?:and|or|only|is|are)\b))"
    r"|(?<!\w)\(?[a-h]\)"
    r"|^[a-hA-H][.:]?$"
)
_OTHER_OPTIONS = (
    r"\b(?:above|below)(?: (?:options?|answers?|choices?|statements?))?(?: (?:are|is) \w+)?$"
    r"|\baforementioned\b"
    r"|\b(?:all|none|both|any|either|neither)(?: of)?(?: the)?"
    r" (?:above|below|given|mentioned|two|three|four|statements?|options?|answers?|choices?)\b"
    # "Both a and b", "only b", "1 and 2 only", "(i) and (ii)"
    r"|\bonly [b-h]\b|\b[a-h]\s*(?:&|and|or|nor)\s*[b-h]\b"
    r"|^(?:both |neither |only )?\(?(?:\d|[ivx]+)\)?\s*(?:&|and|or|nor)\s*\(?(?:\d|[ivx]+)\)?(?: only)?$"
    # "All of the above" and "none of the above" in Tamil
    r"|மேற்கண்ட|மேலே உள்ள|மேற்கூறிய|இவை அனைத்தும்|இவற்றில் எதுவும்"
    r"|\bof (?:these|those|them|the (?:options?|choices?|answers?|others?|rest))\b"
    r"|^(?:all|none|both|neither|either|any|everything|nothing)(?: (?:are|is) \w+)?$"
    r"|^(?:all|both|neither|either|no) (?:statements?|options?|answers?|choices?|reasons?|other)\b"
    r"|\b(?:other|previous|next|first|second|third|fourth|last|same|remaining)"
    r" (?:options?|answers?|choices?|ones?|two|three)\b"
    r"|\b(?:options?|answers?|choices?|statements?) (?:[a-h]|\d|[ivx]+)\b"
)
_RANGE = (
    r"\d\s*(?:-|–|—|to)\s*\d"
    r"|\bbetween\b.*\d.*\band\b.*\d"
    r"|\b(?:less|more|fewer|greater|lower|higher) than\b.*\d"
    r"|\b(?:over|under|at least|at most|up to)\b.*\d"
    r"|\d.*\b(?:or|and) (?:more|less|fewer|over|under|above|below)\b"
)
_SCALE_WORDS = {
    "never", "rarely", "seldom", "occasionally", "sometimes", "often", "frequently", "usually",
    "mostly", "always", "strongly disagree", "disagree", "neutral", "agree", "strongly agree",
    "low", "medium", "moderate", "high", "small", "large",
}
_PLACES = [
    {"1", "i", "first", "1st"}, {"2", "ii", "second", "2nd"}, {"3", "iii", "third", "3rd"},
    {"4", "iv", "fourth", "4th"}, {"5", "v", "fifth", "5th"}, {"6", "vi", "sixth", "6th"},
]
_PROMPT_NAMES_AN_OPTION = (
    r"\b(?:options?|choices?|answers?) (?:\(?[a-h]\)?|\d)(?!\w)"
    r"|\b(?:first|second|third|fourth|last|previous) (?:option|choice|answer)s?\b"
    r"|\border (?:shown|given|listed|below|of the options)\b"
)


def _same_words(text: str) -> str:
    """Options that read the same aloud count as the same."""
    return " ".join(re.sub(r"[.,;:!?]+(?=\s|$)", " ", text.casefold()).split())


def _are_numbered_labels(options: list[str]) -> bool:
    """"Step 1, Step 2, Step 3" and "First, Second, Third", which double as positions."""
    parts = [_same_words(option).rpartition(" ") for option in options]
    same_label = len({before for before, _, _ in parts}) == 1
    return (
        same_label
        and len(options) <= len(_PLACES)
        and all(any(last in names for names in _PLACES[: len(options)]) for _, _, last in parts)
    )


def fixed_order_reason(prompt: str, options: list[str]) -> str | None:
    """Why these options must stay as written, or None when any order means the same."""
    words = [_same_words(option) for option in options]
    if len(set(words)) < len(words):
        return "duplicate"
    if any(re.search(_LETTER, option.strip().rstrip(".")) for option in options):
        return "letter"
    if any(re.search(_OTHER_OPTIONS, option) for option in words):
        return "refers to other options"
    if re.search(_PROMPT_NAMES_AN_OPTION, prompt.casefold()):
        return "named in the question"
    if _are_numbered_labels(options):
        return "numbered labels"
    if all(option in _SCALE_WORDS for option in words) or sum(
        bool(re.search(_RANGE, option)) for option in words
    ) >= 2:
        return "scale"
    return None


def presented_order(learner_id: str, question_id: str, prompt: str, options: list[str]) -> list[str]:
    """The options as this learner sees them. The same call always gives the same order."""
    if fixed_order_reason(prompt, options):
        return list(options)

    def rank(option: str) -> bytes:
        # JSON keeps the parts apart, so no two different sets of parts can give the same text.
        key = json.dumps([_ORDER_VERSION, learner_id, question_id, _same_words(option)])
        return hashlib.sha256(key.encode()).digest()

    return sorted(options, key=rank)
