"""How the tutor speaks and how the page looks. A learner can change all of it by asking."""

from __future__ import annotations

import re

SPEEDS = (0.7, 0.8, 0.95, 1.1, 1.25)
VOICES = ("af_heart", "am_michael", "bf_emma", "bm_george")
CHOICES = {"speed": SPEEDS, "voice": VOICES, "text": ("normal", "large"), "motion": ("full", "calm"), "time": ("normal", "long")}
DEFAULTS = {"speed": 0.95, "voice": "af_heart", "text": "normal", "motion": "full", "time": "normal"}

_TALK = r"\b(speak|speaking|talk|talking|read|reading)\b"
_TEXT = r"\b(text|letters|writing|font)\b"
_BIG, _SMALL = r"\b(bigger|larger|big|large|increase)\b", r"\b(smaller|small|normal|decrease)\b"
_PAGE = r"\b(animations?|background|screen|pictures?)\b"
_MORE_TIME = r"\b(give|need|want|have) (me |us )?(some |a (little |bit )?)?(bit )?(more|extra|longer) time\b( to (think|answer|speak|talk|finish))?\W*$|\bwait (a (bit|little) |for )?longer\b|\bcut(ting)? me off\b|\b(stop|keep) interrupting me\b"
_LESS_TIME = r"\b(don't|do not|stop) wait(ing)? (so|that) long\b|\b(answer|reply) (me )?(faster|sooner|quicker|more quickly)\b|\bwait(ing)? too long\b"
_ASKS = r"\b(make|can|could|please|want|need|increase|decrease|too|bigger|smaller|larger)\b"


def valid(name: str, value: object) -> bool:
    return name in CHOICES and value in CHOICES[name]


def asked(text: str, now: dict) -> tuple[dict, str] | None:
    """The settings a sentence asks for, with the reply. None when it is about something else."""
    said = text.lower()
    about_other = r"^(i|he|she|they|we|people|some|my|it) (?!want|need|would|can't|cannot|can not)"
    if len(said.split()) > 12 or re.search(r"\b(why|what|how) (do|does|is|are|did)\b", said) or re.search(about_other, said):
        return None

    def both(one: str, two: str) -> bool:
        return bool(re.search(one, said) and re.search(two, said))

    if re.search(_MORE_TIME, said):
        return {"time": "long"}, "Of course. I'll wait longer before I answer."
    if re.search(_LESS_TIME, said):
        return {"time": "normal"}, "All right, I'll answer sooner."
    slower = both(_TALK, r"\bslow(er|ly)?\b") or both(_TALK, r"\btoo fast\b") or re.search(r"^(please |can you |could you )*slow down\b", said)
    faster = both(_TALK, r"\b(fast(er)?|quick(er|ly)?)\b") or both(_TALK, r"\btoo slow(ly)?\b")
    if re.search(r"\btoo slow", said):
        slower = None
    if slower or faster:
        at = SPEEDS.index(now["speed"]) + (-1 if slower else 1)
        if not 0 <= at < len(SPEEDS):
            return {}, f"This is the {'slowest' if slower else 'fastest'} I can speak clearly."
        return {"speed": SPEEDS[at]}, "All right, I'll speak more slowly." if slower else "All right, I'll speak a little faster."
    if re.search(_ASKS, said) and (both(_TEXT, r"\btoo (small|tiny|little)\b") or both(_TEXT, _BIG) and not re.search(r"\btoo (big|large)\b", said)):
        return {"text": "large"}, "I've made the words bigger."
    if re.search(_ASKS, said) and both(_TEXT, _SMALL + r"|\btoo (big|large)\b"):
        return {"text": "normal"}, "The words are back to their usual size."
    if both(_PAGE, r"\b(stop|turn off|less|calm|still|reduce)\b"):
        return {"motion": "calm"}, "I've made the screen still."
    if both(_PAGE, r"\b(turn on|bring back|start|move again)\b"):
        return {"motion": "full"}, "The screen can move again."
    if both(r"\bvoice\b", r"\b(different|another|change|other|new)\b"):
        return {"voice": VOICES[(VOICES.index(now["voice"]) + 1) % len(VOICES)]}, "How do I sound now?"
    return None
