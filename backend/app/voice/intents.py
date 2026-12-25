"""Every spoken command in one place: its words, where it works and what it does.

To add a command, add one `Command` here and handle its id in the frontend. The matching, the
list a language model may choose from, the check for the current screen and the answer to
"what does ... mean?" all read this table.

Phrases are written as short templates. `(a|b)` is one of several words, and `[a|b]` is the
same but may be left out: "(scroll|go) down [page]" stands for four phrases. They are expanded
once into a dictionary, so a phrase means one command or none. Small words such as "the" and
"please" are ignored on both sides (see `key`), so the templates leave them out.
"""

import re
from dataclasses import dataclass
from itertools import product
from typing import Literal

Screen = Literal["any", "quiz", "lesson"]


@dataclass(frozen=True)
class Command:
    id: str
    help: str  # The spoken answer to "what does ... mean?"
    phrases: tuple[str, ...] = ()
    screen: Screen = "any"
    # A misheard word may still run this command. Only for commands that are easy to undo.
    allows_near_match: bool = False
    model_may_choose: bool = False


_SUBJECT = "science|math|maths|mathematics|english|social|social science|social studies"
_SHOW = (
    "show|see|go to|take to|scroll to|move to|move on to|jump to|bring to|bring up|bring back|scroll down to|scroll up to"
    "|go down to|go up to|scroll down until i see|scroll down until i can see|scroll up until i can see"
)
_BACK_TO = "go back to|back to|scroll back to|take back to"
_BIT = "little|bit|little bit|small bit|tiny bit|slightly"
_AGAIN = "[again|once more|one more time|once again|one time more]"
_PART = "section|part|paragraph|idea|concept|point|lesson|topic|page"
_PLACES_IN_ORDER = (("a", "first"), ("b", "second"), ("c", "third"), ("d", "fourth"))
_ORDINALS = "first|second|third|fourth|last"


def _read_option(letter: str, names: str) -> Command:
    return Command(
        f"READ_OPTION_{letter.upper()}",
        "It reads one option aloud, and chooses nothing.",
        (
            f"(read|read out|repeat|say|tell) ({names}) {_AGAIN}",
            f"(what is|what's|what was|tell what is|tell what was) [in] ({names}) {_AGAIN}",
            f"what (does|did) ({names}) say",
            f"[say|tell] what ({names}) says",
            f"read {letter} (again|once more|one more time)",
        ),
        screen="quiz",
    )


COMMANDS: tuple[Command, ...] = (
    # --- Pages ---
    Command(
        "OPEN_DASHBOARD",
        "It opens your home page.",
        (
            "(open|show|go to|take to|go back to|back to|return to|start|launch) [my]"
            " (dashboard|home|home page|home screen|main menu|main page|overview)",
            "(home|dashboard|home page|main menu|go home|go back home|take home)",
            "(exit|leave|close|quit) [this] quiz",
        ),
        allows_near_match=True,
        model_may_choose=True,
    ),
    Command(
        "OPEN_LESSON",
        "It opens a lesson. You can name a subject, such as open maths.",
        (
            "(open|go to|take to|start|study|learn|continue|let's study|let's learn|show|put) [my]"
            f" ({_SUBJECT}) [lesson|lessons|subject|chapter|class]",
            f"({_SUBJECT}) (lesson|lessons)",
            "(open|go to|take to|go back to) [my] (lesson|lessons)",
            "(continue|resume) [my] lesson",
            "(continue|resume|keep|let's continue) learning",
            "let's learn",
        ),
        allows_near_match=True,
        model_may_choose=True,
    ),
    Command(
        "START_LESSON",
        "It opens your lesson.",
        ("start", "(start|begin) [my] lesson"),
        allows_near_match=True,
        model_may_choose=True,
    ),
    Command(
        "SELECT_SUBJECT",
        "It tells you which subjects there are.",
        (
            "(show|open|go to|choose|select|change|pick) [my] (subject|subjects)",
            "subjects",
            "(what|which) subjects (are there|do i have|can i do|can i study|can i learn)",
            f"(choose|select|pick) [my] ({_SUBJECT}) [lesson|lessons|subject]",
        ),
        allows_near_match=True,
        model_may_choose=True,
    ),
    Command(
        "OPEN_QUIZ",
        "It starts a quiz.",
        (
            f"(open|start|begin|take|try|go to|take to|launch|give|do|put) [my|this] [{_SUBJECT}] (quiz|test) {_AGAIN}",
            f"({_SUBJECT}) (quiz|test)",
            f"quiz in ({_SUBJECT}) [subject]",
            "(quiz|let's practice|test my knowledge|practice quiz|practice questions)",
            "(open|start|begin|go to) (questions|practice)",
        ),
        allows_near_match=True,
        model_may_choose=True,
    ),
    Command(
        "SHOW_PROGRESS",
        "It shows your points and how each topic is going.",
        (
            "(show|see|open|check|view|go to|take to|let's see|tell) [my]"
            " (progress|score|scores|points|stats|marks|achievements)",
            "progress",
            "how am i doing",
            "how (many points|much) (do i have|have i got|have i finished|i have finished)",
            "what (is|are) my (score|points|marks)",
        ),
        allows_near_match=True,
        model_may_choose=True,
    ),
    Command(
        "OPEN_VOICE_ASSISTANT",
        "It opens the page where you can type or say a question.",
        ("[open|go to|show] voice assistant",),
        model_may_choose=True,
    ),
    Command(
        "GO_BACK",
        "It goes back to the page before this one.",
        (
            "(go back|take back|back|return|back up)",
            "(go back|go|move) (one step|one page|page|step) [back]",
            "(go to|go back to|show|take to|) (previous|last|earlier) (page|screen)",
            "(go back to|take back to|back to) (page|screen) i was on [before]",
        ),
        allows_near_match=True,
        model_may_choose=True,
    ),
    # --- Moving through lessons ---
    *(
        Command(
            command,
            f"It opens the {word} {thing}.",
            (f"[go to|go on to|move to|move on to|skip to|open|show|see|take to] [my] ({words}) ({names})", *extra),
            screen="lesson",
            allows_near_match=True,
            model_may_choose=True,
        )
        for command, word, words, thing, names, extra in (
            ("NEXT_CONCEPT", "next", "next", "idea", "concept|idea|lesson|point|topic", ("forward",)),
            (
                "PREV_CONCEPT", "previous", "previous|earlier", "idea", "concept|idea|lesson|point|topic",
                ("last point", "prev concept", "(go back to|back to) (concept|idea|lesson|topic) [we did] before this [one]"),
            ),
            ("NEXT_CHAPTER", "next", "next", "chapter", "chapter|unit", ()),
            ("PREV_CHAPTER", "previous", "previous|earlier", "chapter", "chapter|unit", ()),
        )
    ),
    # --- The quiz ---
    *(
        Command(
            f"SELECT_OPTION_{letter.upper()}",
            "It chooses that option. Nothing is sent until you say submit answer, and then yes.",
            (f"[select|choose|pick] option {letter}", f"(pick|choose|select|letter|it is|it's|its) {letter}"),
            screen="quiz",
            model_may_choose=True,
        )
        for letter, _ in _PLACES_IN_ORDER
    ),
    *(
        _read_option(letter, f"option {letter}|choice {letter}|{place} option|{place} choice|{place} one")
        for letter, place in _PLACES_IN_ORDER
    ),
    _read_option("last", "last option|last choice|last one"),
    Command(
        "READ_QUESTION",
        "It reads the question and its options aloud.",
        (
            f"(read|read out|repeat|say|tell|ask) [this] question {_AGAIN}",
            "(read|repeat) question (aloud|out loud)",
            f"(read|repeat|tell) question {_AGAIN} (and|with) [all] [its] (options|choices|answers)",
            f"what (is|was) question {_AGAIN}",
        ),
        screen="quiz",
        allows_near_match=True,
        model_may_choose=True,
    ),
    Command(
        "READ_PROMPT",
        "It reads the question without its options.",
        (
            f"(read|repeat|say|tell) only question {_AGAIN}",
            "only [read] question",
            "(read|repeat) question (only|alone)",
            "(read|repeat) question (without|not) options",
        ),
        screen="quiz",
    ),
    Command(
        "READ_OPTIONS",
        "It reads all the options aloud.",
        (
            f"(read|read out|repeat|say|list|give|tell|what are|what were) [only] [all] (options|choices|answers) {_AGAIN}",
            "only [read] options",
            "(read|repeat) options (only|alone)",
        ),
        screen="quiz",
    ),
    Command(
        "NEXT_QUESTION",
        "It opens the next question, after you have answered this one.",
        (
            "next",
            "[go to|move to|move on to|give|show|ask|take to|skip to] [my] next (question|one)",
            "(another question|move on|give another question)",
        ),
        screen="quiz",
        allows_near_match=True,
        model_may_choose=True,
    ),
    Command(
        "HINT",
        "It shows and reads a hint for this question.",
        ("[show|give|need|i need|get|have|tell|is there] (hint|clue)", "help with this question"),
        screen="quiz",
        allows_near_match=True,
        model_may_choose=True,
    ),
    Command("GIVE_HINT", "It shows and reads a hint for this question.", screen="quiz", model_may_choose=True),
    Command(
        "SUBMIT_ANSWER",
        "It sends the option you chose, so that it can be marked. I ask you to say yes first, and until then"
        " nothing is sent.",
        ("submit [my|this] answer", "submit (this|it|that)", "submit", "lock in my answer", "send (it|this|my answer) [in]", "final answer"),
        screen="quiz",
        model_may_choose=True,
    ),
    Command("CONFIRM", "It means yes, when I have asked you a question.", ("confirm",), screen="quiz"),
    # --- Moving the page ---
    *(
        command
        for way, there in (("down", "lower|below"), ("up", "higher|above"))
        for command in (
            Command(
                f"SCROLL_{way.upper()}",
                f"It moves the page {way}.",
                (
                    f"(scroll|go|move|slide|page|swipe|come) [back] {way} [more|further|again]",
                    f"(scroll|move) (page|screen) {way}",
                    f"(scroll|go|move) {way} (page|one page|one screen)",
                    f"[go|scroll|move] ({there.split('|')[0]})",
                    f"(show|see) what (is|was) ({there})",
                    way,
                ),
            ),
            Command(
                f"SCROLL_{way.upper()}_LITTLE",
                f"It moves the page {way} by a small step.",
                (
                    f"[scroll|go|move|slide|come] {way} ({_BIT}) [more]",
                    f"[scroll|go|move|slide|come] ({_BIT}) [more] ({way}|{there.split('|')[0]})",
                ),
            ),
        )
    ),
    Command(
        "SCROLL_MORE",
        "It moves the page further the same way as last time.",
        (
            f"scroll [{_BIT}] (further|more|again|on)",
            "(keep|continue) scrolling",
            f"(show|see) [{_BIT}] (more|rest)",
            f"(go|move) [{_BIT}] further",
            f"[{_BIT}] more",
        ),
    ),
    *(
        Command(
            f"SCROLL_{place.upper()}",
            f"It moves to the {place} of the page.",
            (
                "(scroll|go|move|jump|take|come|go back|scroll back|back) [all way]"
                f" [{way}] to ({names}) [of page|of this page|of my page]",
                f"[show] ({names}) of page",
                f"show ({names})",
                f"(scroll|go) (all way|fully) {way}",
                f"i can't see ({names}) [of page]",
            ),
        )
        for place, way, names in (
            ("top", "up", "top|top part|upper part|upper side|top side"),
            ("bottom", "down", "bottom|end|last|bottom part|lower part|lower side|bottom side"),
        )
    ),
    Command(
        "SHOW_NEXT_PARAGRAPH",
        "It moves the page to the next paragraph.",
        (f"[{_SHOW}] next paragraph", f"({_SHOW}) paragraph after this [one]"),
    ),
    Command(
        "NEXT_SECTION",
        "It moves the page to the next section.",
        (f"[{_SHOW}|skip to] next (section|part)", f"({_SHOW}) (section|part) after this [one]"),
        allows_near_match=True,
        model_may_choose=True,
    ),
    Command(
        "SHOW_PREVIOUS_SECTION",
        "It moves the page to the section before.",
        (
            f"[{_SHOW}|{_BACK_TO}] (previous|earlier) (section|part)",
            f"({_SHOW}|{_BACK_TO}) (section|part|paragraph) before this [one]",
            "go back [one] section",
        ),
    ),
    Command(
        "SHOW_QUESTION",
        "It moves the page to the question.",
        (f"({_SHOW}|{_BACK_TO}|where is) [this] question", "i can't see question", "question is not (visible|seen|showing)", "bring question back [on screen]"),
        screen="quiz",
    ),
    Command(
        "SHOW_OPTIONS",
        "It moves the page to the options.",
        (
            f"({_SHOW}|{_BACK_TO}|where are|i can't see) [all] [remaining|other|rest of|more] (options|choices|answers)",
            "options are not (visible|seen|showing)",
            f"(show|see) ({_ORDINALS}) (option|choice)",
            "(show|see) remaining (ones|answers)",
        ),
        screen="quiz",
    ),
    Command(
        "SHOW_ANSWER",
        "It shows the option you chose.",
        (
            f"({_SHOW}|{_BACK_TO}|where is) my (answer|choice|selection)",
            "(show|see) (answer|option|one|what) i (gave|chose|picked|selected)",
            "(what|which one|which option|which answer) (did i|have i)"
            " (choose|chose|chosen|select|selected|pick|picked|say)",
            "what (is|was) my (answer|choice)",
            "[show|see|tell] (what|which|which one|which option) i (gave|chose|picked|selected)",
        ),
        screen="quiz",
    ),
    Command(
        "SHOW_EXPLANATION",
        "It moves the page to the explanation, after you have answered.",
        (f"({_SHOW}|{_BACK_TO}|where is|i can't see) explanation",),
        screen="quiz",
    ),
    Command(
        "SHOW_SUBMIT",
        "It moves the page to the submit button, and does not press it.",
        (f"({_SHOW}|{_BACK_TO}|where is|i can't see) submit [answer] button", f"({_SHOW}|where is) submit"),
        screen="quiz",
    ),
    # --- Reading aloud ---
    Command(
        "READ_LESSON",
        "It reads the lesson aloud.",
        (
            "(read|narrate|speak|read out) [this|my|whole] (lesson|concept|page|chapter) [aloud|out loud|out]",
            "read (aloud|out loud|this aloud|it aloud|this|it|to)",
            "start narration",
        ),
        screen="lesson",
        allows_near_match=True,
        model_may_choose=True,
    ),
    Command(
        "READ_VISIBLE",
        "It reads only what you can see on the screen now.",
        (
            "(read|read out|tell) (what is|what's|what i see|what i can see|whatever is|whatever's)"
            " [visible|shown|showing|here] [on screen|on page|on this screen|visible on screen]",
            "(read|read out) [this] (screen|visible part|visible text)",
            "what (is|can i see) on [my] screen",
        ),
    ),
    Command(
        "PAUSE_READING",
        "It pauses the reading. Say continue to carry on from the same sentence.",
        (
            "pause [this] [reading|speaking|narration|lesson|speech]",
            "pause (it|here|there)",
            "(pause|stop|stop reading|stop speaking|pause reading) for (minute|one minute|moment|bit|while|second)",
            "(wait|hold on|hang on|one minute|one moment|one second|minute|moment)",
            "(wait|wait for|hold on|hold on for|hang on|give) (minute|second|moment|bit|one minute|one second|one moment)",
        ),
    ),
    Command(
        "RESUME_READING",
        "It carries on reading from where it was paused.",
        (
            "(resume|continue|unpause|carry on|go on|keep going|read on)",
            "(resume|continue|carry on|go on|keep|start) (reading|speaking) [again|from there|from where you stopped]",
            "(resume|continue|unpause) narration",
            "(continue|resume|start) from (where you stopped|where you left off|there|here)",
        ),
    ),
    Command(
        "STOP_SPEAKING",
        "It stops the reading. I keep listening.",
        (
            "stop (speaking|talking|reading|voice|speech|narration|reading aloud|saying that)",
            "(be quiet|quiet|hush|silence|mute voice|keep quiet|enough|that's enough|that is enough)",
            "(don't|do not) (read|speak|talk|read it|read this)",
        ),
        allows_near_match=True,
        model_may_choose=True,
    ),
    Command(
        "REPEAT",
        "It says the last thing again.",
        (
            "repeat [that|it|this|again|once|once more]",
            "(say|read|tell|repeat) [it|that|this] (again|once more|one more time|once again|one time more)",
            "(once again|one more time|again) (tell|say|read|repeat)",
            "(again|once more|once again|one more time|pardon|come again|what did you say)",
            "(i didn't|i did not|i couldn't) hear [that|you|it|properly]",
        ),
        allows_near_match=True,
        model_may_choose=True,
    ),
    Command(
        "REPEAT_SENTENCE",
        "It reads the last sentence again.",
        (f"(repeat|read|say|tell) [that|this] [last|previous|same] (sentence|line) {_AGAIN}",),
    ),
    Command(
        "REPEAT_POINT",
        "It reads this paragraph again.",
        ("(repeat|read|say) [that|this] [key|same|current] (point|paragraph) [again|once more|one more time]",),
        screen="lesson",
        model_may_choose=True,
    ),
    Command(
        "READ_PREVIOUS_PARAGRAPH",
        "It reads the paragraph before this one.",
        (
            f"(read|repeat|say) (previous|last|earlier) (paragraph|point) {_AGAIN}",
            f"(read|repeat) paragraph before [this|this one] {_AGAIN}",
            f"[{_BACK_TO}] previous paragraph",
            "go back [one] paragraph",
        ),
        screen="lesson",
    ),
    Command(
        "SKIP_PARAGRAPH",
        "It skips to the next paragraph and reads that.",
        ("skip [this|that] [paragraph|part|point|one|bit]", "(skip to|read) next paragraph", "skip (ahead|forward|it)"),
        screen="lesson",
    ),
    Command(
        "READ_FROM_START",
        "It reads from the beginning.",
        (
            "(read|start|begin|repeat|read it|read this|start reading|start reading it|read again|start again|read lesson|read page"
            "|read whole lesson|start lesson) [again] from (beginning|start|starting|top|first) [again]",
            "(start over|read everything again|read whole lesson again|from beginning)",
        ),
        screen="lesson",
    ),
    *(
        Command(
            command,
            f"It makes my voice {word}.",
            (
                f"[speak|read|talk|go|say it|read it|say that|read that|read this] [{_BIT}|any] [more] ({words})",
                f"(you are|you're|this is|that is|it is|it's) [speaking|talking|reading|going] too {opposite}",
                f"too {opposite}",
                *extra,
            ),
        )
        for command, word, words, opposite, extra in (
            (
                "SPEAK_SLOWER", "slower", "slower|slowly|slow", "fast",
                (f"slow down [{_BIT}]", "(slowly|slower) (speak|read|talk|tell)", "not (so|too|that) fast", "(reduce|decrease|lower) [reading] speed"),
            ),
            (
                "SPEAK_FASTER", "faster", "faster|quicker|quickly|fast", "slow",
                (f"speed up [{_BIT}]", f"hurry up [{_BIT}]", "not (so|too|that) slow", "increase [reading] speed"),
            ),
        )
    ),
    Command(
        "SPEAK_NORMAL",
        "It sets my voice to its usual speed.",
        (
            "[return to|go back to|back to|change to|set|use|speak at|speak in|read at|read in] (normal|usual) speed",
            "(speak|read|talk) (normally|normal)",
            "(return|go back|back|change|set it|change it|change speed|set speed) to normal",
            "reset speed",
        ),
    ),
    Command(
        "EXPLAIN_AGAIN",
        "It reads this part again. After an answer, it reads the explanation.",
        (
            f"explain [this|that|it] {_AGAIN}",
            f"explain [this|that] [current|same|last] ({_PART}) {_AGAIN}",
            "(explain|tell|say) [this|that|it] [in] (another|different|easier|simpler) way",
            "(i don't|i didn't|i do not|i did not|i can't|i couldn't) (understand|get) [this|that|it]",
            "read explanation [again]",
            "[tell|show] why [is|was] (it|that|this) [is|was] (right|wrong|correct|incorrect) [answer]",
        ),
        allows_near_match=True,
    ),
    # --- The app itself ---
    Command(
        "STOP",
        "It stops the reading. I keep listening.",
        ("stop",),
        allows_near_match=True,
        model_may_choose=True,
    ),
    Command(
        "STOP_LISTENING",
        "It turns the microphone off. You then need to press the voice button to turn it on again.",
        (
            "stop listening",
            "pause voice",
            "(turn off|switch off) (microphone|mic|voice control|voice)",
            "stop voice control",
        ),
        allows_near_match=True,
        model_may_choose=True,
    ),
    Command(
        "CANCEL",
        "It drops what I just asked you, and nothing is sent.",
        ("cancel [that|it|this]", "(never mind|forget it|leave it)"),
        allows_near_match=True,
        model_may_choose=True,
    ),
    Command(
        "TRY_AGAIN",
        "It loads the page again, if it did not open.",
        ("try [that|it|loading] (again|one more time|once more)", "(retry|reload)", "reload [this] page", "load [it|this page|page] again"),
    ),
    Command(
        "HELP",
        "It tells you what you can say.",
        (
            "(help|i need help|instructions|what can you do|what can i do here|how do i use this|show commands)",
            "(what|which|tell what) [all] [things] (can i|i can) (say|ask) [here]",
            "[tell|say] what you can do",
        ),
        allows_near_match=True,
        model_may_choose=True,
    ),
    Command(
        "LOG_OUT",
        "It signs you out. I ask you to say yes first, and you need your PIN to come back.",
        ("(log|sign) (out|off)", "(logout|signout|logoff)"),
    ),
)

BY_ID = {command.id: command for command in COMMANDS}

# Understood, but no page carries these out yet. The learner is told so, and nothing happens.
# Remove an id from this set when its handler exists.
NOT_BUILT_YET = {
    "SCROLL_DOWN", "SCROLL_DOWN_LITTLE", "SCROLL_UP", "SCROLL_UP_LITTLE", "SCROLL_MORE", "SCROLL_TOP",
    "SCROLL_BOTTOM", "SHOW_NEXT_PARAGRAPH", "SHOW_PREVIOUS_SECTION", "SHOW_QUESTION",
    "SHOW_OPTIONS", "SHOW_ANSWER", "SHOW_EXPLANATION", "SHOW_SUBMIT", "READ_VISIBLE", "PAUSE_READING",
    "RESUME_READING", "REPEAT_SENTENCE", "READ_PREVIOUS_PARAGRAPH", "SKIP_PARAGRAPH", "SPEAK_SLOWER",
    "SPEAK_FASTER", "SPEAK_NORMAL",
}

_SMALL_WORDS = re.compile(
    r"\b(?:(?:to|for) (?:me|us|you)|the|an|me|your|just|very|really|some|please|kindly|now|then|also|okay|ok"
    r"|sir|madam|ma'am|teacher|miss)\b"
)
# "Take a quiz" has an article, and "read option a again" has a letter.
_ARTICLE_A = re.compile(r"\ba (?!(?:again|once|one|and|or|says?)\b)")


def key(text: str) -> str:
    """Lower-case words without the small ones. Two texts with one key ask for the same thing."""
    return " ".join(_ARTICLE_A.sub("", " ".join(_SMALL_WORDS.sub(" ", text).split())).split())


def expand(template: str) -> list[str]:
    """Every phrase a template stands for."""
    choices = []
    for group, optional, plain in re.findall(r"\(([^)]*)\)|\[([^\]]*)\]|([^()\[\]]+)", template):
        if plain:
            choices.append([plain])
        else:
            choices.append((group or optional).split("|") + ([""] if optional else []))
    return [" ".join("".join(words).split()) for words in product(*choices)]


def _phrase_book() -> dict[str, str]:
    book: dict[str, str] = {}
    for command in COMMANDS:
        for template in command.phrases:
            for phrase in expand(template):
                if key(phrase) != phrase:
                    raise ValueError(f"{phrase!r} has small words, which are never compared")
                if book.setdefault(phrase, command.id) != command.id:
                    raise ValueError(f"{phrase!r} means both {book[phrase]} and {command.id}")
    return book


PHRASES = _phrase_book()
