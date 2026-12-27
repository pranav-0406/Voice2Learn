"""How likely it is that a quiz answer was misheard.

Whisper gives each piece of text a clearness, its average log probability. When speech is noisy
or cut off, Whisper still tends to write one of the choices, because the choices are its hint. Its
clearness is then low. The two fitted numbers below turn clearness into a chance of being wrong.
They come from computer voices (tests/hearing_check.py and tests/fairness_check.py), not from learners.
"""

from __future__ import annotations

from math import exp

START, STEEPNESS = -5.40, 6.83
ASK_FROM = 0.10  # with at least this much doubt, ask before marking. A third of answers with 10% to 40% doubt were misheard.
YES_MISHEARD = 0.05  # an assumption: how often "no" is taken for "yes", or "yes" for "no"


def doubt(clearness: float | None) -> float:
    """The chance that the choice we heard is not the one they meant. Typed answers have none."""
    return 0.0 if clearness is None else 1 / (1 + exp(-(START - STEEPNESS * clearness)))


def after_yes(before: float) -> float:
    """What is left of the doubt once they have agreed that this is their answer."""
    wrong, right = before * YES_MISHEARD, (1 - before) * (1 - YES_MISHEARD)
    return wrong / (wrong + right)


def least_clear(*parts: float | None) -> float | None:
    """The clearness of words joined from several turns."""
    return min((part for part in parts if part is not None), default=None)
