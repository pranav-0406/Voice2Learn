"""How long to wait before answering. Learned from each person's own pauses, and longer when they ask."""

from __future__ import annotations

import re

USUAL, LONG, MOST = 1.3, 2.5, 3.0  # seconds
UNFINISHED_WAIT = 2.7  # extra seconds after words that sound unfinished
WORTH_LEARNING = 0.3
KEPT = 10  # sentences

_OPEN_END = re.compile(r"(,|-|–|—|\.{2,}|…|\b(um+|uh+|er+m*|hm+|because|and|but|or|so|the|to|of|like|i think|maybe|sorry|actually|i mean|no,? wait))\W*$", re.I)


def unfinished(text: str) -> bool:
    """The words stop where more should follow, as in "it's because" or "yes. No, wait"."""
    return bool(_OPEN_END.search(text.strip()))


def pace(pauses: list[float], more_time: bool = False) -> float:
    """The silence that ends a turn. It follows the second longest recent pause, so one odd pause changes nothing."""
    usual = sorted(pauses, reverse=True)[1] if len(pauses) > 1 else 0
    return min(MOST, max(LONG if more_time else USUAL, usual * 1.25))


def learn(pauses: list[float], longest: float) -> list[float]:
    return [*pauses, round(longest, 2)][-KEPT:]
