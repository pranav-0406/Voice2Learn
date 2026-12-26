"""Turns one transcript into one command, a quiz answer, a question, or a request to say it again.

The rules run in a fixed order, and each one can only make the result safer:

1. A sentence that is exactly a known phrase runs, once polite words are removed.
2. A question about a command is answered. "What does submit mean?" submits nothing.
3. The sentence is cut where the learner stops, refuses or changes their mind. What is left
   must be one known command. A refused command never runs, and two commands are asked about.
4. An unfinished request is asked about.
5. A misheard word may still run a command, if that command is easy to undo.

Everything else is an answer, a question or unknown, and changes nothing here. This is a set of
rules and not a trained classifier. The words themselves are in `intents.py`.
"""

import re
import string
from collections.abc import Iterator
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Literal

from app.voice.intents import BY_ID, PHRASES, key
from app.voice.navigation import places_in, unclear_navigation

Intent = Literal["command", "quiz_answer", "question", "unknown"]

CHOOSING_VERBS = ("choose ", "select ", "pick ")
QUESTION_STARTERS = ("what", "why", "how", "when", "where", "who", "which", "can you tell me", "tell me")

# These send an answer or end the session. They run only when the sentence is nothing else.
NEEDS_PLAIN_WORDS = {"SUBMIT_ANSWER", "CONFIRM", "LOG_OUT"}
# "No retry" may be a refusal, and "next question, just joking" a joke. Next to a "no", or to
# words that are not understood, these are doubtful as well.
_DOUBTFUL_AFTER_NO = NEEDS_PLAIN_WORDS | {"TRY_AGAIN", "NEXT_QUESTION"}
# "Maybe submit" and "can I confirm?" are thoughts and questions. Elsewhere such words are only polite.
_THINKING_ALOUD = re.compile(r"\b(?:maybe|i think|let me|let us|(?:can|could|may) i|why|need|don't|won't|can't|couldn't)\b")
_ONLY_POLITE = re.compile(r"(?:(?:please|kindly|now|okay|ok|so|and|then) ?)*")

_FIRST_SOUND = re.compile(r"[b-hj-z]")
_BEFORE_A_LETTER = {"option", "letter", "answer", "choice", "is", "it's", "with", "for", "to", "choose", "select", "pick", "mark", "be", "or", "not", "no"}
_FILLERS = re.compile(r"\b(?:u+m+|u+h+|e+r+m*|h+m+|a+h+)\b")
_POLITE_START = re.compile(
    r"^(?:so|and|well|alright|right|hey|hello|hi|yeah|first|okay so|do one thing|i think|maybe"
    r"|(?:can|could|will|would) (?:you|we)|(?:can|could|may) i|you can|let me|let us|i said"
    r"|(?:why don't|can't|couldn't|won't) you|don't you have|why not"
    r"|i (?:want|need|would like) to know|i (?:want|need|would like|like) (?:you )?to|i want|i'd like (?:you )?to|i choose|i pick|help me(?: to)?"
    r"|please|kindly|just|then|now)(?: |$)"
)
_POLITE_END = re.compile(
    r"(?:^| )(?:please|now|for me|once|then|first|only|so far|thanks|thank you|if you can"
    r"|(?:only )?i want(?: to (?:go|see|hear|read|open))?|you (?:tell|read|show|open))$"
)
# "Go to maths, no?" asks politely. It takes nothing back.
_TAG_QUESTION = re.compile(r",?\s+(?:no|na|right|yes|okay|ok)\s*\?\s*$", re.IGNORECASE)

# The learner takes back what was said before. "No" counts only next to a pause or a command.
_CORRECTION = r"(?:oh )?(?:sorry|i mean|i meant|actually|wait|rather|oops|my mistake|no no|no|nah|nope)"
_CORRECTION_ONLY = re.compile(rf"(?:{_CORRECTION}(?: |$))+")
_REFUSAL = re.compile(
    r"\b(?:not|never|nor|neither|without|except|dont|didnt|cannot|\w+n't|instead of|rather than|but not"
    r"|anything but|any .* but|no need)\b"
)
_REFUSING_WORDS = re.compile(
    r"^(?:please )?(?:(?:i|you|we) )?(?:(?:do|did|will|would|should|can|must) not|dont|didnt|cannot|not|never|\w+n't"
    r"|no need to|instead of|rather than|without)(?: (?:say|said|mean|want|need|ask|like))?(?: (?:to|you to|for|the word))? ?"
)
# A refusal that ends here refuses whatever comes next: "Don't. Go to the next question."
_OPEN_REFUSAL = re.compile(r"\b(?:not|never|dont|didnt|\w+n't|say|said|want|to|need|mean)$")

# "Not too much" sets a limit and refuses nothing.
_LIMIT = re.compile(r"^not (?:too|so|that|very) (?:much|far|fast|slow|quickly|slowly|high|low|long)$")
# "I can't see it" is a reason, and refuses nothing.
_REASON = re.compile(
    r"^i (?:can't|cannot|couldn't|didn't|don't|am not able to|was not able to) (?:\w+ )?"
    r"(?:see|hear|understand|follow|get|know|read|remember)\b"
)
# "Read just the question" leaves something out. In other places "just" adds nothing.
_JUST = re.compile(r"\bjust (?=(?:the )?(?:question|options|choices|answers)\b)", re.IGNORECASE)
# "We finished this chapter, open the next one" is about chapters.
_NEXT_ONE = re.compile(r"\b(next|previous) one\b", re.IGNORECASE)
_PLACES = re.compile(r"\b(chapter|paragraph|section|part|idea|topic|lesson|question)\b", re.IGNORECASE)
# What follows is what somebody said, or what might happen, and not a request.
_REPORTS = re.compile(r"\b(?:say|says|said|saying|tell|tells|told|asked|asks|called|if|when|because|that|the|a|to|word)$")
# Said next to a request, these add nothing.
_ADDS_NOTHING = {"", "show", "tell", "tell it", "do it", "do that", "see", "look", "listen", "yes", "yeah", "good", "i got it"}
# A near match must keep every one of these, because the opposite is only a few letters away.
_KEEP_EXACTLY = re.compile(
    r"\b(?:up|down|top|bottom|start|end|first|last|next|previous|before|after|more|less|faster|slower|fast|slow"
    r"|stop|start|pause|continue|open|close|show|read|on|off|in|out|question|options?|answers?|lessons?"
    r"|chapters?|subjects?|page)\b"
)

_NAMED = r"(?:the )?(?:word |command |button )?(.+?)(?: (?:button|command|word))?"
_ABOUT_A_COMMAND = [
    re.compile(pattern)
    for pattern in (
        rf"what (?:does|do|is|did|was)? ?{_NAMED} (?:means?|meant|does|do|for)",
        rf"(?:what|tell me what)(?: will| would)? happens? (?:if|when) (?:i|we|you) (?:say|press|choose|use|click|tap)? ?{_NAMED}",
        rf"(?:tell me |what is |what's )?(?:the )?meaning of {_NAMED}",
        rf"(?:how|when|why) (?:do|can|should|would|must) (?:i|we) (?:say |use |press )?{_NAMED}",
        rf"(?:should|must|shall) (?:i|we) (?:say |press )?{_NAMED}",
        rf"do (?:i|we) (?:have|need) to (?:say |press )?{_NAMED}",
        rf"what if (?:i|we) (?:say |press )?{_NAMED}",
        rf"(?:is it|is this) (?:okay|ok|time) to (?:say |press )?{_NAMED}",
    )
]
_ASKING = re.compile(r"^(?:(?:can|could|will|would) you )?(?:please )?(?:(?:tell|explain to) me |explain |say )?(?=what|how|when|why|the meaning)")

_UNFINISHED = {
    "Which way? Say scroll down or scroll up.": "scroll|go|move|scroll the page|scroll to|scroll to the|move the page",
    "Where would you like to go? Say home, a subject, quiz or progress.": (
        "go to|go to the|open|open the|open my|take me to|take me to the|take me|go back to|go back to the|show me to"
    ),
    "What should I read? Say read lesson, read question, or read what is visible.": "read|read the|read me|read me the|read out",
    "What should I show? Say show the options, show my answer, or show more.": "show|show me|show the|show me the|show my",
    "The page moves only when you ask, so there is nothing to stop.": "stop scrolling|stop moving|stop the scrolling",
    "Which option? Say its letter.": "read option|read the option|option|select option|choose option|pick option|select|choose",
    "Slower or faster? Say speak slower or speak faster.": "speak|speak a little|change the speed|speed",
}
_ASK_FOR_THE_REST = {phrase: reply for reply, phrases in _UNFINISHED.items() for phrase in phrases.split("|")}

_PHRASES_BY_LENGTH: dict[int, list[str]] = {}
for _phrase in PHRASES:
    _PHRASES_BY_LENGTH.setdefault(len(_phrase), []).append(_phrase)

_DID_NOTHING = "Okay, I did nothing. Tell me what you would like to do."


@dataclass(frozen=True)
class Interpretation:
    intent: Intent
    confidence: float
    command: str | None = None
    answer: str | None = None
    # The words the command was taken from, without what the learner took back.
    request: str | None = None
    # What to say to the learner instead of acting.
    reply: str | None = None
    # The letter of the quiz option that a longer sentence settles on. The page has the last word.
    option: str | None = None
    # The reply is only a guess about an unclear sentence, so a better reading may replace it.
    guess: bool = False


@dataclass(frozen=True)
class _Clause:
    text: str
    corrects: bool  # The learner took back what came before.

    @property
    def refused(self) -> bool:
        return bool(_REFUSAL.search(self.text)) and not _LIMIT.match(self.text)


_NO_APOSTROPHE = re.compile(r"\b(don|didn|doesn|isn|aren|wasn|can|won|couldn|wouldn|shouldn|haven|hasn)t\b")


def normalise(text: str) -> str:
    text = _NO_APOSTROPHE.sub(r"\1't", text.casefold().replace("’", "'"))
    return " ".join("".join(char if char.isalnum() or char == "'" else " " for char in text).split())


def without_repeats(text: str) -> str:
    """"Scroll scroll down" and "go to the bot bottom" are one request each."""
    words: list[str] = []
    for word in _FILLERS.sub(" ", text).split():
        last = words[-1] if words else ""
        # "P p pause". After "option" a single letter is an answer.
        if _FIRST_SOUND.fullmatch(last) and word != last and word.startswith(last) and (len(words) < 2 or words[-2] not in _BEFORE_A_LETTER):
            words.pop()
            last = words[-1] if words else ""
        # A word that stopped part-way. "No" and "not" also start other words, and must stay.
        if 1 < len(last) <= 4 and word != last and word.startswith(last) and last not in {"no", "not", "to", "the", "in", "on"}:
            words.pop()
        words.append(word)
        for size in range(1, 4):
            if len(words) >= 2 * size and words[-size:] == words[-2 * size : -size]:
                del words[-size:]
                break
    return " ".join(words)


def cores(text: str) -> Iterator[str]:
    """The words themselves, then the same words with fewer and fewer polite words around them."""
    waiting, seen = [text], {text}
    while waiting:
        words = waiting.pop(0)
        yield words
        for polite in (_POLITE_END, _POLITE_START):
            shorter = polite.sub("", words, count=1).strip()
            if shorter and shorter not in seen:
                seen.add(shorter)
                waiting.append(shorter)


def _exact(text: str) -> tuple[str, str] | None:
    """The command for these words, and the words themselves, once polite words are gone."""
    for words in cores(text):
        if command := PHRASES.get(key(words)):
            before = text[: text.index(words)]
            if command in NEEDS_PLAIN_WORDS and _THINKING_ALOUD.search(before):
                return None
            if command == "CONFIRM" and not _ONLY_POLITE.fullmatch(before):
                return None
            return command, words
    return None


def _after(earlier: str, fragment: str) -> tuple[str, str] | None:
    """"Up" after "scroll down" means "scroll up": the end of the earlier request is replaced."""
    if len(fragment.split()) > 4:
        return None
    words = earlier.split()
    for kept in range(len(words) - 1, 0, -1):
        if found := _exact(" ".join([*words[:kept], fragment])):
            return found
    return None


def clauses_of(text: str) -> list[_Clause]:
    """Cuts a sentence at its pauses, and at words such as "sorry" and "I meant"."""
    clauses: list[_Clause] = []
    corrects = False
    for part in re.split(r"[,.;:!?…—–]+(?=\s|$)|\s-\s", text):
        words = without_repeats(normalise(part))
        while words:
            opening = _CORRECTION_ONLY.match(words)
            if opening:
                corrects = True
                words = words[opening.end() :].strip()
                continue
            # In the middle, only clear words count. "There is no next question" takes nothing back,
            # unless a whole command came first: "scroll down no scroll up".
            middle = re.search(r" (?=(?:sorry|i mean|i meant|actually|oops|wait)\b)", words)
            plain_no = next(
                (gap for gap in re.finditer(r" (?=no\b)", words) if _exact(words[: gap.start()])), None
            )
            gaps = [gap.start() for gap in (middle, plain_no) if gap]
            end = min(gaps, default=len(words))
            clauses.append(_Clause(words[:end], corrects))
            corrects = False
            words = words[end:].strip()
    if corrects:
        clauses.append(_Clause("", True))
    return clauses


def _several(text: str) -> list[tuple[str, str]]:
    """The commands in "go home and open maths", when every part is one."""
    parts = [part.strip() for part in re.split(r"\b(?:and then|and|then|or|but)\b", text) if part.strip()]
    found = [_exact(part) for part in parts]
    return [match for match in found if match] if len(parts) > 1 and all(found) else []


def _ask_which(found: list[tuple[str, str]]) -> str:
    first, second = found[0][1], found[1][1]
    return f"I heard {first}, and also {second}. I can do one at a time. Which one first?"


def _refused_words(clause: str) -> str:
    return _REFUSING_WORDS.sub("", clause, count=1).strip()


def _from_clauses(clauses: list[_Clause]) -> tuple[str, str] | str | None:
    """The one command that is left, a reply when there is none, or None when this is not a request."""
    if not clauses:
        return None  # "Hmmm" and nothing else.
    kept: list[tuple[str, str]] = []
    earlier = ""
    refused_command = False
    unknown = False
    careful = clauses[0].corrects

    for index, clause in enumerate(clauses):
        if not clause.text:
            if {command for command, _ in kept} == {"PAUSE_READING"}:
                return kept[-1]  # "One minute, please wait" asks for the same thing twice.
            # "Go home, no": taken back, with nothing in its place.
            return _DID_NOTHING if kept or refused_command else None
        following = clauses[index + 1] if index + 1 < len(clauses) else None
        if following and not clause.refused and f"{following.text} ".startswith(f"{clause.text} "):
            continue  # "Scroll, scroll up" is a new start.
        if _LIMIT.match(clause.text) or key(clause.text) in _ADDS_NOTHING:
            continue

        own = _exact(clause.text)
        if not own and _REASON.match(clause.text):
            careful = unknown = True
            continue
        if clause.refused and not (own and all(own[0] == command for command, _ in kept)):
            careful = True
            rest = _refused_words(clause.text)
            other = _exact(rest) or (_after(earlier, rest) if rest and earlier else None)
            refused_command = refused_command or other is not None
            if _OPEN_REFUSAL.search(clause.text):
                return _DID_NOTHING if any(_exact(c.text) for c in clauses) else None
            if kept:
                # "Scroll up, not down" keeps the first request. "Go home, not now" does not.
                kept = [match for match in kept if other and other[0] != match[0]]
                if not kept:
                    return _DID_NOTHING
            else:
                earlier = rest or earlier
            continue

        match = own or (_after(earlier, clause.text) if earlier else None)
        if clause.corrects:
            careful = True
            kept = []
            unknown = False
        if match:
            kept.append(match)
            earlier = match[1]
        elif several := _several(clause.text):
            kept.extend(several)
        elif _REPORTS.search(clause.text) or clause.text.startswith(QUESTION_STARTERS):
            return None  # "My teacher said, go back."
        else:
            unknown = True

    commands = {command for command, _ in kept}
    if not commands:
        return _DID_NOTHING if refused_command and not unknown else None
    # "Go back, this is the wrong page" gives a reason. One word among others proves little:
    # "plants need water, light, more".
    if unknown and any(len(words.split()) < 2 for _, words in kept):
        return None
    if len(commands) > 1:
        asked = {command: (command, words) for command, words in kept}
        if "SPEAK_SLOWER" in asked and asked.keys() <= {"REPEAT", "REPEAT_POINT", "SPEAK_SLOWER"}:
            return asked["SPEAK_SLOWER"]  # "Say that again, slowly": this repeats it too.
        return _ask_which(list(asked.values()))
    if (careful or unknown) and commands & _DOUBTFUL_AFTER_NO:
        return _Guess(f"I did nothing yet. If you want that, please say only: {kept[-1][1].removeprefix('please ')}.")
    return kept[-1]


def _about_a_command(text: str) -> str | None:
    """The answer to "what does submit mean?", when the words really name a command."""
    text = _ASKING.sub("", text)
    for pattern in _ABOUT_A_COMMAND:
        match = pattern.fullmatch(text)
        found = _exact(match[1]) if match else None
        if found:
            return f"{found[1].capitalize()}. {BY_ID[found[0]].help}"
    return None


def _nearest(text: str) -> tuple[str, str, float] | None:
    """The closest phrase, when it is close enough and no other command is nearly as close."""
    text = key(text)
    if len(text) < 4:
        return None
    # "Open social science" is close to "open social science quiz", and "next chapter" to "text
    # chapter". A near match may fix a misheard word, but must not add, drop or swap a place or
    # a word that decides the meaning.
    places, fixed = places_in(text), _KEEP_EXACTLY.findall(text)
    matcher = SequenceMatcher(None, "", text)
    best: dict[str, tuple[float, str]] = {}
    # A phrase of a very different length cannot reach the limit, so most are never compared.
    for length in range(max(4, len(text) * 2 // 3), len(text) * 3 // 2 + 1):
        for phrase in _PHRASES_BY_LENGTH.get(length, ()):
            matcher.set_seq1(phrase)
            if matcher.quick_ratio() < 0.84 or matcher.ratio() < 0.8:
                continue
            if (places and places != places_in(phrase)) or not _same_direction(fixed, phrase):
                continue
            command = PHRASES[phrase]
            best[command] = max(best.get(command, (0, "")), (matcher.ratio(), phrase))
    ranked = sorted(((score, phrase, command) for command, (score, phrase) in best.items()), reverse=True)
    if not ranked or ranked[0][0] < 0.84 or (len(ranked) > 1 and ranked[0][0] - ranked[1][0] < 0.04):
        return None
    score, phrase, command = ranked[0]
    return (command, phrase, score) if _only_misheard(text, phrase) else None


# These are heard well, and they point at something. They are not a misheard name of a page.
_POINTING_WORDS = {"that", "this", "it", "there", "those", "them", "these", "here"}


def _only_misheard(heard: str, phrase: str) -> bool:
    """The words that differ sound alike. "Animals chapter" is not a misheard "maths chapter"."""
    said, meant = heard.split(), phrase.split()
    other = [word for word in said if word not in meant]
    missing = [word for word in meant if word not in said]
    if not other or not missing:
        return not other or not _POINTING_WORDS & set(other)
    if _POINTING_WORDS & set(other):
        return False
    return SequenceMatcher(None, "".join(other), "".join(missing)).ratio() >= 0.6


def _same_direction(fixed: list[str], phrase: str) -> bool:
    """Every deciding word that was heard is in the phrase. The phrase may have one that was misheard."""
    decided = _KEEP_EXACTLY.findall(phrase)
    return all(word in decided for word in fixed)


class _Guess(str):
    """A reply to a sentence that was not understood well."""


def _command_or_reply(cleaned: str) -> tuple[str, str, float] | str | None:
    # "Go back and read that again" is one request.
    cleaned = re.sub(r"(?i)\bgo back and (?=(?:read|repeat|say|explain)\b)", "", cleaned)
    cleaned = _JUST.sub("only ", _TAG_QUESTION.sub("?", cleaned))
    if one := _NEXT_ONE.search(cleaned):
        if named := _PLACES.findall(cleaned[: one.start()]):
            cleaned = _NEXT_ONE.sub(rf"\1 {named[-1]}", cleaned)
    whole = without_repeats(normalise(cleaned))
    if found := _exact(whole):
        return *found, 1.0 if found[1] == whole else 0.94
    if about := _about_a_command(whole):
        return about
    if unclear := unclear_navigation(whole):
        # Two places in one breath. A correction such as "maths, no sorry, science" names two
        # as well, so the clauses are read first.
        found = _from_clauses(clauses_of(cleaned))
        return (*found, 0.9) if isinstance(found, tuple) else found or _Guess(unclear)
    found = _from_clauses(clauses_of(cleaned))
    if isinstance(found, tuple):
        return *found, 0.9
    if found:
        return found
    if _exact(whole) is None and whole in _ASK_FOR_THE_REST:
        return _ASK_FOR_THE_REST[whole]
    # "Unit 3" and "chapter 2" name one place in the book. The curriculum resolver finds it.
    if re.search(r"\b(?:unit|chapter) (?:number |no )?\w+", whole) or _REFUSAL.search(whole):
        return None
    near = _nearest(whole)
    if near and BY_ID[near[0]].allows_near_match:
        return near[0], near[1], 0.84
    if near and near[0] not in NEEDS_PLAIN_WORDS:
        return _Guess(f"I heard: {whole}. If you meant {near[1]}, please say that again.")
    return None


def interpret_text(text: str, active_quiz: bool) -> Interpretation:
    """Classify only clear commands, questions, or answers in an active quiz context."""
    cleaned = " ".join(text.split())
    if not cleaned.strip(string.punctuation + " "):
        return Interpretation(intent="unknown", confidence=0.0)
    normalised = normalise(cleaned)

    found = _command_or_reply(cleaned)
    if active_quiz and isinstance(found, tuple) and found[0] == "READ_LESSON" and "lesson" not in normalised:
        # "Read it" means what is on the screen.
        found = ("READ_QUESTION", *found[1:])
    if active_quiz and _belongs_to_the_quiz(found, normalised):
        found = None
    if isinstance(found, tuple):
        command, request, confidence = found
        return Interpretation("command", confidence, command=command, request=request)
    if isinstance(found, str):
        return Interpretation("unknown", 0.5, reply=str(found), guess=isinstance(found, _Guess))
    if cleaned.endswith("?") or normalised.startswith(QUESTION_STARTERS):
        return Interpretation(intent="question", confidence=0.9)
    if active_quiz and len(cleaned) >= 2 and normalised not in {"maybe", "i do not know", "not sure"}:
        return Interpretation(intent="quiz_answer", confidence=0.8, answer=cleaned)
    return Interpretation(intent="unknown", confidence=0.2)


def _belongs_to_the_quiz(found: tuple[str, str, float] | str | None, normalised: str) -> bool:
    """The browser knows the options and still has the punctuation, so it reads these itself."""
    if isinstance(found, tuple):
        # "Choose science" may be the answer. "A, no, option C" is a changed one.
        return (found[0] == "SELECT_SUBJECT" and normalised.startswith(CHOOSING_VERBS)) or (
            found[0].startswith("SELECT_OPTION") and found[2] < 0.94
        )
    if found and found.startswith("Which option?"):
        return True  # The quiz asks this itself, next to the question.
    # "Not option A" is about the question on the screen.
    return found == _DID_NOTHING and re.search(r"\boption \w\b", normalised) is not None
