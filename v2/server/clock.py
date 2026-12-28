"""The date and time, from this computer's clock. The language model has no clock and makes one up."""
import re
from datetime import datetime, timedelta

_LEAD = r"(?:(?:hey|hello|okay|ok|so|um+|uh+|please|teacher|tutor|and|but|no|wait|actually|can you|could you|will you|do you know|tell me|say|i asked|i want to know|i mean) )*"
_TAIL = r"(?: (?:today|now|right now|please|it is|is it|it is today|is it today|is it now|it is now|sir|teacher|currently|at the moment|again))*"
_WHAT = r"(?:what(?: s| is| was)?|which|whats|give me|the current)?"
_ASKS = [
    ("tomorrow", re.compile(rf"{_LEAD}{_WHAT}(?: is| the| day| date)* tomorrow(?: s)?(?: (?:date|day))?")),
    ("yesterday", re.compile(rf"{_LEAD}{_WHAT}(?: is| was| the| day| date)* yesterday(?: s)?(?: (?:date|day))?")),
    ("time", re.compile(rf"{_LEAD}{_WHAT} ?(?:is )?(?:the )?(?:current |exact )?time{_TAIL}")),
    ("year", re.compile(rf"{_LEAD}{_WHAT} ?(?:is )?(?:the |this )?(?:current )?year{_TAIL}")),
    ("month", re.compile(rf"{_LEAD}{_WHAT} ?(?:is )?(?:the |this )?(?:current )?month{_TAIL}")),
    ("date", re.compile(rf"{_LEAD}{_WHAT} ?(?:is )?(?:the |today s |todays )?(?:current |exact )?(?:date|day){_TAIL}")),
    ("date", re.compile(rf"{_LEAD}what(?: s| is) today")),
]


def asked(said: str, now: datetime | None = None) -> str | None:
    """The answer to "what's the date?" and the like, or None. `said` is in plain lower-case words."""
    now = now or datetime.now()
    kind = next((kind for kind, pattern in _ASKS if pattern.fullmatch(said)), None)
    if not kind or not re.search(r"\b(?:what|whats|which|tell|give|know|say|today|now|current|asked|tomorrow|yesterday)\b", said):
        return None
    day = lambda when: f"{when:%A}, {when.day} {when:%B} {when.year}"
    return {
        "date": f"Today is {day(now)}.",
        "tomorrow": f"Tomorrow is {day(now + timedelta(days=1))}.",
        "yesterday": f"Yesterday was {day(now - timedelta(days=1))}.",
        "time": f"It is {now.hour % 12 or 12}:{now.minute:02} {'AM' if now.hour < 12 else 'PM'}.",
        "year": f"It is {now.year}.",
        "month": f"It is {now:%B} {now.year}.",
    }[kind]
