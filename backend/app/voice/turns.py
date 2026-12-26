"""Whether the words heard so far are a finished request.

The browser asks this while the learner is silent, to decide how long to keep listening. The
answer comes from the same phrases that run the commands, so a new command is known here too.

It never decides what to do. "Unknown" is the usual answer for a question or an answer in the
learner's own words, and only means a normal wait.
"""

import re
from typing import Literal

from app.voice.intents import PHRASES, key
from app.voice.interpreter import _command_or_reply, normalise, without_repeats, cores

TurnState = Literal["complete", "unknown", "incomplete"]

# Whisper writes a voice that trails off as "Open..." or "Option -".
_TRAILS_OFF = re.compile(r"(?:\.{2,}|…|[-–—,])\s*$")
_HESITATES = re.compile(r"(?:^| )(?:u+m+|u+h+|e+r+m*|h+m+)$")
_START_OF_OPTION = re.compile(r"(?:o+p?t? ?)+")
_TAKES_BACK = re.compile(r".* (?:sorry|wait|actually|oops|rather|no|not|i mean|i meant)$|(?:i mean|i meant|sorry|wait|actually)$")

# Nobody ends a request with one of these words.
_MORE_TO_COME = set(
    "option letter the an first second third fourth last next previous would will i'm i am but is was it's its that's my"
    " your and or to of in for with from at on about not open select choose pick show read go change think mean meant"
    " please i'd i'll want like need can could because so if when what which how chapter unit number".split()
)

# Every beginning of a phrase, with the commands it can still become.
_BEGINNINGS: dict[str, set[str]] = {}
for _phrase, _command in PHRASES.items():
    _words = _phrase.split()
    for _length in range(1, len(_words)):
        _BEGINNINGS.setdefault(" ".join(_words[:_length]), set()).add(_command)


def turn_state(text: str) -> TurnState:
    heard = normalise(text)
    words = without_repeats(heard)
    if not words or _TRAILS_OFF.search(text) or _HESITATES.search(heard) or _START_OF_OPTION.fullmatch(words):
        return "incomplete"
    if words in {"no", "nope", "nah"}:
        return "complete"

    found = _command_or_reply(" ".join(text.split()))
    if isinstance(found, tuple):
        command, phrase, _ = found
        # "Next" is a request, and also the start of "next chapter".
        return "unknown" if _BEGINNINGS.get(key(phrase), set()) - {command} else "complete"
    if _TAKES_BACK.fullmatch(words) or words.split()[-1] in _MORE_TO_COME:
        return "incomplete"
    if any(key(core) in _BEGINNINGS for core in cores(words)):
        return "incomplete"
    return "unknown"
