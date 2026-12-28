"""Does the learner want the tutor to stop talking? Decided by rules, because it has to work at once and every time."""
import re

BEFORE = r"(?:(?:no|please|ok|okay|hey|wait|just|now|tutor|teacher|oh|um+|uh+|yes|and|sir|madam|i said|can you|could you|will you|you can|you should|i want you to|kindly) )*"
AFTER = r"(?: (?:it|that|this|talking|speaking|reading|please|now|there|for now|for a minute|a minute|a second|right now|stop|okay|ok|no|sir|teacher))*"
STOP = re.compile(rf"{BEFORE}(?:stop|shut up|be quiet|quiet|enough|that s enough|pause|silence|hush|stop){AFTER}")
# "Stop the quiz" is a request about the quiz. The voice stops, and the whole sentence is still acted on.
WHOLE = re.compile(rf"{BEFORE}(?:stop|pause) (?:the|this|my)?\s?(?:quiz|test|lesson|questions?|revision)\b.*")


def asks_to_stop(said: str, talking: bool) -> str | None:
    """None when it is not a request to stop. Otherwise what is left to do, such as "go to dashboard", or "".

    `said` is in plain lower-case words. At the end of a sentence, "stop" counts only while the tutor talks,
    because "friction makes the ball stop" is an answer.
    """
    if WHOLE.fullmatch(said):
        return said
    if found := STOP.match(said):
        rest = said[found.end():]
        if not rest:
            return ""
        # "Stop. Go to dashboard." has a second request. "Stop signs are red" does not.
        if rest.startswith(" ") and re.match(r" (?:and |then |i want |i d |let s |can |could |please |go|open|show|take|give|start|ask|tell|teach|explain|repeat|say|change|next|what|why|how|option|submit)\b", rest):
            return re.sub(r"^(?:and |then )+", "", rest.strip())
        return None
    if talking and len(said.split()) <= 6 and re.search(r"\bstop(?: it| please| now| talking)?$", said) and not re.search(r"\b(?:don t|not|never|does|did|do|when|why|how|bus|full|will|to|makes?)\b", said):
        return ""
    return None
