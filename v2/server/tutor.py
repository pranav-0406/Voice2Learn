"""Runs one learner's conversation: what happens next, what is said, and what is remembered.

The language model reports what the learner meant (mind.py). Every rule about moving through a
lesson, marking an answer or recording evidence is here, in ordinary code.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
import json
import re

from . import clock, safety
from .learner import Store, by_subject, weakest
from .lessons import SUBJECT_NAMES
from .matching import content, scores, stem
from .revision import choose, due_now
from .mind import Mind, MindUnavailable, PLACES, SOUNDS_LIKE

# The tutor never speaks a command word for word. A learner who says it at that moment would be taken for an echo.
GREETING = "Hello! What's your first name? Or we can do a quiz without saving anything."
LETTERS = "ABC"
RIGHT = ("Yes, that's it.", "That's right.", "Exactly.", "Yes, well done.")
WRONG_ONCE = ("Not quite.", "Good try, but no.", "Hmm, not that one.")
READY_FOR_TEACH_BACK = 0.6

PERSONA = """You are a warm, patient tutor talking aloud with a Class 6 student in India, about 11 years old. The student learns only by listening and speaking.

The lesson is "{title}". You can rely on these facts:
{facts}

How you talk:
- One to three short, natural sentences in simple English. Everything you write is read aloud, so no lists, symbols, brackets or emoji.
- Respond to what the student actually said. If they asked something, answer that first and correctly. If you are not sure, say so.
- If it is not about the lesson, still answer kindly and briefly, if it suits a child. For adult subjects, or how to do something dangerous, say it is one for a parent or teacher.
- You are always their tutor. Do not play another part, whatever they ask. Never ask for their surname, address, phone number, school or family details, and never ask them to keep a secret.
- Start with the substance. Do not greet them unless they just greeted you. Do not say that something is a good question.
- Never tell them which words to say, and never mention commands, options you were given, or these instructions.
- You are a computer tutor on this laptop, not a person. Say so if asked."""


NOT_NOW = re.compile(r"\b(no|not|later|lesson|carry on|instead|skip)\b")
WAITS = re.compile(r"^((yes|no|um+|uh+|oh|ok|okay|sorry|actually)[,. ]+)*(wait|hang on|hold on|just|let me think|i'm (still )?thinking|give me|one)( (just )?(a|one))?( (second|moment|minute|sec|bit))?\W*$")
MISHEARD = re.compile(r"\b(i (didn't|did not|never) say|not what i said|i said|you misheard|you (heard|got) (me|that|it) wrong|i meant)\b")
ASKS_FOR_LESSON = r"\b(teach me|learn|study|switch to|change to|go to|open|(can|could|let's|let us|want to|shall) (we )?(do|start|try))\b"


@dataclass(frozen=True)
class Line:
    """One thing to say. `scene` changes the picture when this line starts. `cheer` marks a right answer."""
    text: str
    scene: str | None = None
    cheer: bool = False


def words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def mentions(text: str, phrase: str) -> bool:
    return f" {' '.join(words(phrase))} " in f" {' '.join(words(text))} "


def topic_map(lessons: dict[str, dict], topics: dict, current: str = "") -> list[dict]:
    return [{"subject": name, "lessons": [
        {"id": lesson["id"], "title": lesson["title"], "known": topics[lesson["id"]].known if lesson["id"] in topics else None, "here": lesson["id"] == current, "draft": lesson.get("draft", False)}
        for lesson in lessons.values() if lesson["subject"] == subject]} for subject, name in SUBJECT_NAMES.items()]


def wanted(heard: str) -> str:
    """Only what they settled on: "plants, no wait, animals" and "not plants, animals" both ask for animals."""
    last = re.split(r"\b(?:no,? wait|no,? sorry|no,? make it|actually|i mean)\b", heard, flags=re.I)[-1]
    heard = last if content(last) else heard
    without = re.sub(r"\bnot [^,.]+[,.]", " ", heard, flags=re.I)
    without = without if content(without) else heard
    return re.sub(r"\b(open|read|start|play|full|whole|long|longer|short|big|complete|entire|lessons?|summary|study|show|take|give)\b", " ", without, flags=re.I)


def about(lesson: dict) -> str:
    """The title, with the school name for the topic from its id, such as geometry for "Lines and angles"."""
    return f"{lesson['title']}. {lesson['id'].replace('-', ' ')}"


def listed(names: list[str], joined: str = "and") -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} {joined} {names[-1]}"


SUBJECTS = {name.lower(): key for key, name in SUBJECT_NAMES.items()}
SUBJECTS.update({"math": "mathematics", "mathematics": "mathematics", "social": "social_science",
                 "social studies": "social_science", "sst": "social_science"})
SUBJECT_WORDS = "|".join(SUBJECTS)
QUIZ = re.compile(rf"(?:(?:can|could) (?:i|we|you) |i want (?:to )?|let s )?"
                  rf"(?:(?:open|start|take|do|try|play|give me) )?(?:(?:a|the|my) )?"
                  rf"(?:(?P<before>{SUBJECT_WORDS}) )?quiz(?: me)?(?: (?:on|in|for) (?P<after>{SUBJECT_WORDS}))?")
OPTION = re.compile(r"(?:(?:um+|uh+|no|wait|oh|just|actually|yes|okay|but) )*(?:(?:i (?:mean|meant|said)|change (?:it |that |my answer )?to|make it|"
                    r"i (?:think|choose|pick|want)(?: it s)?|i ll (?:take|go with)|my answer is|the answer is|it s|select) )?"
                    r"(?:the )?(?:(?:option|letter|choice|answer|number) )?([a-z0-9]+)(?: one| option)?(?: please| instead)?")
POSITIONS = {**SOUNDS_LIKE, **PLACES, "1": 0, "one": 0, "2": 1, "two": 1, "3": 2, "three": 2}
_LETTER = "a|ay|b|be|bee|c|see|sea"
# What comes after one of these replaces what came before it.
CORRECTION = re.compile(r"\b(?:no|wait|sorry|actually|i mean|i meant|make it|change (?:it |that |my answer )?to)\b")
# "a" is refused only where it must be the letter, because "it is not a solid" is an answer.
REFUSED = re.compile(rf"\b(?:not|(?:i )?(?:don t|do not|didn t|did not) (?:want|mean|pick|choose|say)) (?:the )?(?:option |letter )?({_LETTER})(?= (?:(?:but|i|it s|no|option) )*(?:want |mean |meant )?(?:option |letter )?(?:{_LETTER})\b|$)")
# "Submit" is often written down as one of these. That is safe, because a read-back and a yes must still follow.
SUBMIT = re.compile(r"\b(?:submit\w*|summit\w*|submission|submet|sub (?:mit|met|meet)|sabmit|some ?it)\b")
YES = re.compile(r"(?:yes|yeah|yep|yup|ya|yah|haan)(?: (?:yes|yeah|please|that|s|is|it|right|correct|my|the|answer|do|go|ahead|sir|madam|maam|teacher|submit\w*|summit\w*))*")
TOPICS = re.compile(r"(?:(?:i want to |can you |can we |let s )?(?:go(?: back)? to|open|show(?: me)?|take me(?: back)? to|see|browse|back to) )?(?:the |my |all )?(?:dash ?board|topics|topic list|home|home page|main page|main menu|menu)")
# Only ordinary code marks an answer. The model may not sound as if it had.
VERDICT = re.compile(r"\b(?:(?:that|it|you|answer|choice)(?: is|'s|’s| are|'re|’re| was| were| got it)?(?: \w+)? (?:right|correct|wrong|incorrect)|got it right|well done|good job|great job|nice work|exactly|correct answer|right answer|spot on|you got it|not quite|marked|submitted)\b|^(?:correct|right|perfect|excellent)\b", re.I)
# Agreement that is not a clear yes. The choice is read back again.
NEARLY_YES = {"okay", "ok", "sure", "right", "correct", "fine", "yes okay", "ok yes", "okay yes", "i think so", "yes i think so", "i m sure"}
WAS_WRONG = re.compile(r"\b(?:i (?:mean|meant|said)|(?:didn t|did not) (?:say|mean)|change (?:it|that|my answer)|misheard)\b")


def names_choice(said: str, choices: list[str]) -> int | None:
    """The one choice these exact words stand for: its letter, its place or its full text."""
    exact = [i for i, choice in enumerate(choices) if command(choice) == said]
    if len(exact) == 1:
        return exact[0]
    match = OPTION.fullmatch(said)
    if match and match[1] in POSITIONS:
        return POSITIONS[match[1]]
    if match:
        exact = [i for i, choice in enumerate(choices) if command(choice) == match[1]]
    return exact[0] if len(exact) == 1 else None


def settled_choice(said: str, choices: list[str]) -> int | None:
    """What they settled on: "B, no, I meant A" and "not B, A" are both A."""
    if (whole := names_choice(said, choices)) is not None:
        return whole
    kept = re.sub(r"\b(?:but|i want|it s) ", "", REFUSED.sub(" ", said))
    last = " ".join(CORRECTION.split(kept)[-1].split())
    return names_choice(last, choices) if last else None


def command(text: str) -> str:
    """Normalise politeness and initial hesitations only. Never use this to accept a submission."""
    return re.sub(r"^(?:(?:um+|uh+|erm+|please|okay) )+| please$", "", " ".join(words(text)))


class Tutor:
    def __init__(self, lessons: dict[str, dict], store: Store, mind: Mind, learner_id: int | None = None) -> None:
        self.lessons, self.store, self.mind = lessons, store, mind
        self.learner_id = learner_id
        self.mode = "who"  # who, hello, choosing, lesson, quiz, teach, done
        self.lesson = next(iter(lessons.values()))
        self.part = 0
        self.questions: list[dict] = []
        self.at = 0
        self.tried: list[int] = []
        self.hinted = False
        self.pending: int | None = None
        self.note = lambda what, **details: None  # replaced while a test is recorded
        self.confirming = False
        self.graded = False  # this question is finished, and the next one has not been asked yet
        self.just_saved = False  # an answer was saved in the turn before this one
        self.knows_submit = False  # they have submitted once, so the reminder is not needed any more
        self.practice = False
        self.subject_quiz = False
        self.right_first_time = 0
        self.home: dict | None = None  # the lesson to go back to after revision, which visits several
        self.offered_revision = False
        self.told: set[int] = set()
        self.explained = ""
        self.name_offered: str | None = None
        self.last: list[Line] = []
        self.history: list[tuple[str, str]] = []
        self._turn = 0
        self.in_confidence = False  # the learner told something private, so the screen does not keep it

    # ---- what the screen shows ----

    def view(self) -> dict:
        learner = self.store.learner(self.learner_id) if self.learner_id else None
        view = {"in_confidence": self.in_confidence, "mode": self.mode, "learner": learner["name"] if learner else None, "learner_id": None if self.practice else self.learner_id,
                "practice": self.practice, "lesson": self.lesson["title"],
                "subject": SUBJECT_NAMES[self.lesson["subject"]], "parts": [part["name"] for part in self.lesson["parts"]], "part": self.part}
        if self.mode == "subject":
            view["subjects"] = list(self._subjects().values())
        if self.mode == "quiz":
            question = self.question
            view["question"] = {"id": question["id"], "graded": self.graded, "prompt": question["prompt"], "choices": question["choices"], "tried": self.tried,
                                "pending": self.pending, "confirming": self.confirming, "revising": self.home is not None, "number": self.at + 1, "of": len(self.questions)}
        if self.mode == "choosing":
            view["map"] = self.map()
        if self.mode == "teach":
            view["told"] = sorted(self.told)
        return view

    @property
    def question(self) -> dict:
        return self.questions[self.at]

    def situation(self) -> dict:
        if self.mode == "lesson":
            part = self.lesson["parts"][self.part]
            return {"mode": "lesson", "name": part["name"], "ask": part["ask"]}
        if self.mode == "quiz":
            return {"mode": "quiz", "prompt": self.question["prompt"], "choices": self.question["choices"], "pending": None}
        return {"mode": "teach" if self.mode == "teach" else "done" if self.mode == "done" else "hello", "lesson": self.lesson["title"]}

    def map(self) -> list[dict]:
        """Every lesson with how well this learner knows it, for the picture of all topics."""
        return topic_map(self.lessons, self.store.topics(self.learner_id) if self.learner_id else {}, self.lesson["id"])

    # ---- the conversation ----

    async def _said(self, lines: AsyncIterator[Line]) -> AsyncIterator[Line]:
        """Passes lines on and keeps them for "say that again" and for context."""
        spoken: list[Line] = []
        try:
            async for line in lines:
                spoken.append(line)
                yield line
        finally:
            if spoken:
                self.last = spoken
                self.history.append(("Tutor", " ".join(line.text for line in spoken)))
                self.history = self.history[-8:]

    async def start(self) -> AsyncIterator[Line]:
        async for line in self._said(self._start()):
            yield line

    async def open(self, lesson_id: str) -> AsyncIterator[Line]:
        """A lesson picked on the screen."""
        self._open(lesson_id)
        async for line in self._said(self._teach(f"Let's look at {self.lesson['title']}.")):
            yield line

    async def hear(self, heard: str) -> AsyncIterator[Line]:
        self._turn += 1
        # A readback authorises one immediate, unambiguous reply only. Revoke it
        # before the first await so interrupted / confidential turns cannot reuse it.
        accept = self.confirming and YES.fullmatch(" ".join(words(heard))) and "?" not in heard
        self.confirming = False
        if self.graded:
            self._step()  # they spoke before the next question was asked, so that is where we are now
        kind = await self.mind.concern(heard)
        self.in_confidence = kind in ("danger", "unsure", "sad", "private")
        if kind:
            # Not added to the history, so the language model never answers it or repeats it.
            async for line in self._said(self._care(kind)):
                yield line
            return
        self.history.append(("Student", heard))
        async for line in self._said(self._hear(heard, bool(accept))):
            yield line

    async def _care(self, kind: str) -> AsyncIterator[Line]:
        """Words written by people, from safety.py. The lesson, the quiz and the record stay as they were."""
        for text in safety.reply(kind):
            yield Line(self._back_to_work(text))

    def _back_to_work(self, text: str) -> str:
        if self.mode == "quiz":
            return text.replace("Shall we go on?", f"Here is the question again. {self.question['prompt']}")
        return text.replace("Shall we go on?", "What's your name?") if self.mode == "who" else text

    async def _start(self) -> AsyncIterator[Line]:
        if self.mode == "quiz":
            self.confirming = self.in_confidence = False
            if self.graded:
                self._step()
        if self.mode == "quiz":
            status = f"You chose {LETTERS[self.pending]}, {self.question['choices'][self.pending]}. It is not submitted yet." if self.pending is not None else "Take your time."
            yield Line(f"We're back. {status}", "text:?")
            async for line in self._ask():
                yield line
            return
        if self.learner_id and self.store.learner(self.learner_id):
            async for line in self._welcome():
                yield line
            return
        self.mode = "who"
        yield Line(GREETING, "mixed")

    async def _welcome(self) -> AsyncIterator[Line]:
        learner = self.store.learner(self.learner_id)
        self.mode = "hello"
        if learner["lesson_id"] in self.lessons:
            self.lesson, self.part = self.lessons[learner["lesson_id"]], min(learner["part"], len(self.lessons[learner["lesson_id"]]["parts"]) - 1)
            yield Line(f"Welcome back, {learner['name']}.", "mixed")
            if weak := self._to_practise():
                yield Line(f"Last time, {weak['title']} was a little tricky.")
            place = f"We were on {self.lesson['title']}, talking about {self.lesson['parts'][self.part]['name']}."
            if due := len(self._due()):
                self.offered_revision = True
                yield Line(place)
                yield Line(f"But first, {'one question is' if due == 1 else f'{due} questions are'} ready to try again. Shall we do {'it' if due == 1 else 'some of them'} now?")
            else:
                yield Line(f"{place} Shall we carry on, or do something else?")
        else:
            yield Line(f"Nice to meet you, {learner['name']}.", "mixed")
            yield Line(f"I thought we could start with {self.lesson['title']}, from science. Shall we, or would you like something else?")

    async def _hear(self, heard: str, accept: bool) -> AsyncIterator[Line]:
        said = command(heard)
        if self.mode in ("quiz", "done", "hello") and self._changes_saved_answer(heard):
            self.just_saved = False
            yield Line("That answer is already saved, so I can't change it." + (" This is a new question." if self.mode == "quiz" else ""))
            if self.mode == "quiz":
                async for line in self._ask():
                    yield line
            return
        self.just_saved = False
        if answer := clock.asked(said):
            yield Line(answer)
            if self.mode == "quiz":
                yield Line("Now, back to the question. " + self.question["prompt"])
            return
        if said in {"hello", "hi", "hey", "hello there", "hello teacher", "hi teacher", "namaste"}:
            self.name_offered = None
            if self.mode == "who":
                yield Line("Hello! What name shall I call you? Or we can do a quiz first.")
            elif self.mode == "quiz":
                yield Line("Hi! I'm here. Take your time with this question.")
            elif self.mode == "subject":
                yield Line("Hi! Which subject would you like?")
            elif self.mode == "lesson":
                yield Line(f"Hello! {self.lesson['parts'][self.part]['ask']}")
            else:
                yield Line("Hello! What would you like to learn today?")
            return
        if said in {"stop", "stop it", "stop please", "stop talking", "be quiet", "enough"} and self.mode not in ("subject", "teach"):
            # The voice has already stopped (session.py), so only say what can be done now.
            yield Line("I've stopped. Tell me when to go on." + (" If you want to leave, say stop the quiz." if self.mode == "quiz" else ""))
            return
        if self.learner_id and said in {"quiz on this lesson", "quiz me on this lesson", "lesson quiz", "quiz this lesson"}:
            if self.home:
                self._back_home()
            flow = self._start_quiz()
        elif (request := QUIZ.fullmatch(said)) and self.mode in ("lesson", "teach", "done") and not self.subject_quiz and not (
                request["before"] or request["after"] or said.startswith("open")):
            # "Give me the quiz" straight after a lesson means that lesson. "Open quiz" always asks for the subject.
            if self.home:
                self._back_home()
            flow = self._start_quiz()
        elif request:
            if self.mode == "who":
                # A guest gets a private, connection-local store. Never expose its
                # numeric ID to the browser as a reconnect token for a saved profile.
                self.store = Store(":memory:")
                self.learner_id = self.store.add("Practice")
                self.practice = True
                self.name_offered = None
            if self.home:
                self._back_home()
            self._fresh_question()
            self.offered_revision = False
            self.mode = "subject"
            flow = self._pick_subject(request["before"] or request["after"] or "")
        elif self.mode == "who" and TOPICS.fullmatch(said):
            yield Line("Tell me your first name, and then I'll show you your topics.")
            return
        elif self.learner_id and TOPICS.fullmatch(said):
            self._fresh_question()
            if self.home:
                self._back_home()
            self.mode = "choosing"
            yield Line("Which topic would you like to explore?", "mixed")
            return
        elif self.mode == "subject":
            flow = self._pick_subject(said)
        elif self.mode == "who":
            flow = self._who(heard)
        elif self.mode == "quiz":
            flow = self._quiz_turn(heard, said, accept)
        elif self.mode == "choosing":
            flow = self._choose_lesson(heard)
        elif self.mode == "teach":
            flow = self._listen_to_lesson(heard)
        else:
            flow = self._act(heard)
        async for line in flow:
            yield line

    def _names_lesson(self, heard: str) -> dict | None:
        """The lesson asked for by name, as in "teach me about sea turtles". Works in the middle of a quiz too."""
        if not re.search(ASKS_FOR_LESSON, heard.lower()):
            return None
        said = content(heard)
        named = [lesson for lesson in self.lessons.values() if said and (said <= content(lesson["title"]) or content(lesson["title"]) <= said)]
        return named[0] if len(named) == 1 and named[0] is not self.lesson else None

    async def _act(self, heard: str) -> AsyncIterator[Line]:
        if WAITS.match(heard.lower().strip()):
            self.pending = None
            yield Line("Take your time.")
            return
        if lesson := self._names_lesson(heard):
            self._open(lesson["id"])
            async for line in self._teach(f"Let's look at {lesson['title']}."):
                yield line
            return
        if self.mode == "quiz" and len(self.tried) == 1 and MISHEARD.search(heard.lower()):
            # Understand first. If the model has stopped, the saved answer must stay as it was.
            meaning = await self.mind.decide(heard, self.situation())
            if meaning.action in ("choose", "unsure_choice"):
                async for line in self._answer_again(meaning.option):
                    yield line
            else:
                yield Line("Sorry. What was your answer?")
            return
        meaning = await self.mind.decide(heard, self.situation())
        action = meaning.action
        self.note("understood", action=action, option=meaning.option, by="language model")
        if action == "next" and self.offered_revision and not NOT_NOW.search(heard.lower()):
            action = "revise"
        self.offered_revision = False
        flow = {
            "revise": self._revise,
            "talk": lambda: self._talk(heard),
            "next": lambda: self._next(heard),
            "back": self._back,
            "repeat": self._repeat,
            "simpler": self._simpler,
            "start_quiz": self._start_quiz,
            "teach_back": self._start_teach_back,
            "change_lesson": lambda: self._choose_lesson(heard),
            "progress": self._progress,
            "choose": lambda: self._check(meaning.option),
            "unsure_choice": lambda: self._check(meaning.option),
            "hint": self._hint,
            "skip": self._skip,
            "stop": self._leave,
        }[action]()
        async for line in flow:
            yield line

    # ---- who is talking ----

    async def _who(self, heard: str) -> AsyncIterator[Line]:
        people = {person["name"]: person["id"] for person in self.store.learners()}
        refused = {name for name in people if re.search(rf"\b(?:not|isn't|isnt|never) (?:called |named )?{re.escape(name)}\b", heard, re.I)}
        named = [name for name in people if mentions(heard, name) and name not in refused]
        known = named[0] if len(named) == 1 else None
        if known:
            self.learner_id = people[known]
        else:
            form = {"type": "object", "properties": {"agrees": {"type": "string", "enum": ["yes", "no", "neither"]}, "name": {"type": "string", "pattern": "^[A-Za-z .'-]{0,30}$"}}, "required": ["agrees", "name"]}
            examples = [("I am Ravi Kumar", "neither", "Ravi Kumar"), ("yes that's right", "yes", ""), ("no it's Anu", "no", "Anu"), ("hello", "neither", ""), ("someone new", "neither", ""), ("um Fatima", "neither", "Fatima"), ("no", "no", "")]
            messages = [{"role": "system", "content": "A tutor asked a student for their name, or asked whether a name is right. Copy the student's own name from what they said, or leave it empty if they did not say one. Never invent a name."}]
            for said, agrees, name in examples:
                messages += [{"role": "user", "content": said}, {"role": "assistant", "content": json.dumps({"agrees": agrees, "name": name})}]
            if self.name_offered and re.fullmatch(r"yes[.!]?", heard.strip(), re.I):
                raw = {"agrees": "yes"}
            elif match := re.fullmatch(r"my name is ([a-z][a-z'-]{0,24})[.!]?", heard.strip(), re.I):
                raw = {"name": match[1]}
            else:
                raw = await self.mind.ask_json(messages + [{"role": "user", "content": heard}], form)
            name = " ".join(str(raw.get("name", "")).split()).strip(" .'-")
            if name and ({"option", "quiz", "answer", "submit"} & set(words(name)) or not mentions(heard, name) or name.casefold() in {other.casefold() for other in refused}):
                name = ""
            if self.name_offered and raw.get("agrees") == "yes":
                self.learner_id = self.store.add(self.name_offered)
            elif name:
                self.name_offered = name[0].upper() + name[1:]
                yield Line(f"Did you say {self.name_offered}?")
                return
            else:
                self.name_offered = None
                greeting = "Hello! " if words(heard)[:1] in (["hello"], ["hi"], ["hey"]) else ""
                yield Line(f"{greeting}What name shall I call you?")
                return
        self.name_offered = None
        async for line in self._welcome():
            yield line

    # ---- lessons ----

    async def _teach(self, lead: str = "") -> AsyncIterator[Line]:
        self.mode, self.explained = "lesson", ""
        part = self.lesson["parts"][self.part]
        if lead and self.lesson.get("draft"):
            lead += " This is a new lesson that a teacher has not checked yet."
        self.store.remember_place(self.learner_id, self.lesson["id"], self.part)
        if lead:
            # A picture may show already. A drawing waits, because it grows sentence by sentence.
            yield Line(lead, "draw:none" if part["scene"].startswith("draw:") else part["scene"])
        for number, sentence in enumerate(re.split(r"(?<=[.!?])\s+", part["teach"])):
            yield Line(sentence, part["scene"] if number == 0 else None)
        yield Line(part["ask"])

    async def _next(self, heard: str) -> AsyncIterator[Line]:
        if self.mode in ("hello", "done"):
            if self.mode == "done":
                self._open(self._suggest())
            async for line in self._teach(f"Let's look at {self.lesson['title']}." if self.part == 0 else ""):
                yield line
            return
        part = self.lesson["parts"][self.part]
        moving_on = len(words(heard)) <= 4 and set(words(heard)) <= {"ok", "okay", "yes", "yeah", "next", "go", "on", "carry", "continue", "move", "please", "sure", "ready", "and", "then"}
        if not moving_on:
            async for line in self._open_reply(f"You asked: \"{part['ask']}\" The student answered: \"{heard}\" Respond to their answer in one short sentence. Say if it fits. Do not ask anything.", limit=1):
                yield line
        if self.part + 1 < len(self.lesson["parts"]):
            self.part += 1
            async for line in self._teach():
                yield line
        else:
            async for line in self._finish_lesson():
                yield line

    async def _finish_lesson(self) -> AsyncIterator[Line]:
        self.mode = "done"
        yield Line(f"That's all of {self.lesson['title']}.", "mixed")
        yield Line("Would you like some questions on it, or do you want to teach it back to me in your own words?")

    async def _back(self) -> AsyncIterator[Line]:
        lead = "" if self.part else "This is the first part, so here it is again."
        self.part = max(0, self.part - 1)
        async for line in self._teach(lead):
            yield line

    async def _repeat(self) -> AsyncIterator[Line]:
        if self.mode == "quiz":
            async for line in self._ask():
                yield line
        elif self.mode == "lesson" and not self.explained:
            async for line in self._teach():
                yield line
        else:
            for line in self.last or [Line("I haven't said anything yet.")]:
                yield line

    async def _simpler(self) -> AsyncIterator[Line]:
        part = self.lesson["parts"][self.part]
        before = f" You already tried this, so use a new example: \"{self.explained}\"" if self.explained else ""
        said = []
        async for line in self._open_reply(f"The student did not understand this: \"{part['teach']}\" Explain the same idea again in easier words. Use one everyday example from an Indian home, kitchen or playground, and say how the example shows the idea.{before} Three short sentences. Do not ask anything.", limit=4):
            said.append(line.text)
            yield line
        self.explained = " ".join(said)
        yield Line("Is that clearer?")

    async def _talk(self, heard: str) -> AsyncIterator[Line]:
        async for line in self._open_reply(self._moment() + f"\nThe student says: \"{heard}\""):
            yield line

    def _moment(self) -> str:
        recent = "\n".join(f"{who}: {what[:300]}" for who, what in self.history[-5:-1])
        text = f"Conversation so far:\n{recent}\n" if recent else ""
        if self.mode == "quiz":
            text += (f"\nThe student is answering this question: \"{self.question['prompt']}\" Choices: {', '.join(self.question['choices'])}. "
                     "Do not say, hint or agree which choice is right.")
        return text

    async def _open_reply(self, request: str, limit: int = 3) -> AsyncIterator[Line]:
        """A reply written by the model. In a quiz it is held back if it gives the answer away."""
        heard = self.history[-1][1] if self.history else ""
        facts = "\n".join(f"- {fact}" for fact in [part["teach"] for part in self.lesson["parts"]] + self._elsewhere(heard))
        system = PERSONA.format(title=self.lesson["title"], facts=facts) + "\n" + clock.asked("what is the date")
        count = 0
        async for sentence in self.mind.speak(system, request):
            if not safety.fit_to_say(sentence):
                yield Line(self._back_to_work(safety.UNSUITABLE))
                return
            if self.mode == "quiz" and VERDICT.search(sentence):
                yield Line("I haven't checked your answer yet. " + (
                    f"You have chosen {LETTERS[self.pending]}. Will you submit it, or change it?" if self.pending is not None else "Which one would you choose?"))
                return
            if self.mode == "quiz":
                answer = self.question["choices"][self.question["correct"]]
                if mentions(sentence, answer) and not mentions(heard, answer):
                    if count == 0:
                        yield Line("I can't tell you that one yet, but here is something to think about. " + self.question["hint"])
                    return
            yield Line(sentence)
            count += 1
            if count >= limit:
                return
        if count == 0:
            yield Line("I'm not sure how to answer that. Could you ask me in another way?")

    def _elsewhere(self, heard: str) -> list[str]:
        """Facts from other lessons that a question is about, so the answer comes from the lessons and not from the model's memory."""
        if self.mode == "quiz":
            return []
        parts = [f"{part['name']}. {part['teach']}" for lesson in self.lessons.values() if lesson is not self.lesson for part in lesson["parts"]]
        found = sorted(zip(scores(heard, parts), parts), reverse=True)[:2]
        return [part for score, part in found if score > 2.5]

    # ---- choosing a lesson ----

    def _open(self, lesson_id: str) -> None:
        self._fresh_question()
        self.subject_quiz = False
        self.home, self.offered_revision = None, False
        self.lesson, self.part = self.lessons[lesson_id], 0

    async def _find_lesson(self, heard: str, titles: list[str]) -> dict:
        """What they want to learn: a lesson, only a subject, anything, or neither."""
        heard = wanted(heard) if content(wanted(heard)) else heard
        named = [title for title, lesson in zip(titles, self.lessons.values()) if mentions(heard, title)]
        if len(named) == 1:
            return {"lesson": named[0]}
        named = {"maths": "maths", "math": "maths", "mathematics": "maths", "science": "science", "english": "English", "social": "social science"}
        said = [named[word] for word in words(heard) if word in named]
        if said and not content(heard) - {stem(word).rstrip("e") for word in named} - {"rather", "scienc"}:
            return {"subject": "social science" if "social science" in said else said[-1]}
        # Clear words of a lesson, such as "Ashoka" or "camels", settle it without the model.
        found = scores(heard, [about(lesson) + ". " + " ".join(f"{part['name']}. {part['teach']}" for part in lesson["parts"]) for lesson in self.lessons.values() if not lesson.get("draft")])
        best, second = sorted(found, reverse=True)[:2]
        if best > 2.5 and best > 1.3 * second:
            return {"lesson": [title for title, lesson in zip(titles, self.lessons.values()) if not lesson.get("draft")][found.index(best)]}
        form = {"type": "object", "properties": {"wants": {"type": "string", "enum": ["names a topic", "you choose", "something else"]}}, "required": ["wants"]}
        messages = [{"role": "system", "content": "A tutor asked a student what they want to learn. Say whether the student names a topic, lets the tutor choose, or only wants something else or a list of what there is, without naming one."}]
        for text, wants in (("something about space", "names a topic"), ("I don't want this one", "something else"), ("you choose", "you choose"), ("what else is there", "something else"), ("what lessons do you have", "something else"), ("the turtle one", "names a topic"),
                            ("whatever you like", "you choose"), ("I don't mind", "you choose"), ("show me all of them", "something else"), ("another one please", "something else"), ("why trees are green", "names a topic"), ("hello", "something else")):
            messages += [{"role": "user", "content": text}, {"role": "assistant", "content": json.dumps({"wants": wants})}]
        wants = (await self.mind.ask_json(messages + [{"role": "user", "content": heard}], form)).get("wants")
        if wants != "names a topic":
            return {"subject": "any" if wants == "you choose" else None}
        topics = "\n".join(f"- {lesson['title']} ({lesson['id'].split('-', 1)[1].replace('-', ' ')}): {', '.join(part['name'] for part in lesson['parts'])}" for lesson in self.lessons.values())
        form = {"type": "object", "properties": {"lesson": {"type": "string", "enum": [*titles, "none"]}}, "required": ["lesson"]}
        messages = [{"role": "system", "content": f"Find the lesson that teaches what a student asks for. Answer none if no lesson does. The lessons:\n{topics}"}]
        for text, lesson in (("something about space", "The solar system"), ("cooking pizza", "none"), ("the turtle one", "Sea turtles"), ("how many of this for that, ratios", "Ratio and proportion")):
            messages += [{"role": "user", "content": text}, {"role": "assistant", "content": json.dumps({"lesson": lesson if lesson in titles else "none"})}]
        lesson = (await self.mind.ask_json(messages + [{"role": "user", "content": heard}], form)).get("lesson")
        return {"lesson": lesson} if lesson in titles else {"subject": said[-1] if said else None}

    async def _choose_lesson(self, heard: str) -> AsyncIterator[Line]:
        titles = {lesson["title"]: lesson_id for lesson_id, lesson in self.lessons.items()}
        raw = await self._find_lesson(heard, list(titles))
        if raw.get("lesson") in titles:
            self._open(titles[raw["lesson"]])
            async for line in self._teach(f"All right, {self.lesson['title']}."):
                yield line
            return
        subject = next((key for key, name in SUBJECT_NAMES.items() if name == raw.get("subject")), None)
        if raw.get("subject") == "any":
            self._open(self._suggest())
            async for line in self._teach(f"Then I'll choose {self.lesson['title']}."):
                yield line
        elif subject:
            self.mode = "choosing"
            mine = [lesson for lesson in self.lessons.values() if lesson["subject"] == subject]
            names = [lesson["title"] for lesson in mine if not lesson.get("draft")]
            yield Line(f"In {SUBJECT_NAMES[subject]}, there is {listed(names)}.")
            if len(mine) > len(names):
                yield Line(f"There are also {len(mine) - len(names)} newer lessons on the screen, which a teacher has not checked yet.")
            yield Line("Which one sounds good?")
        elif self.mode == "choosing" and "?" in heard:
            async for line in self._talk(heard):
                yield line
        else:
            self.mode = "choosing"
            yield Line("Sure. We can do science, maths, English or social science.")
            yield Line("What are you in the mood for? You can name a topic too.")

    def _to_practise(self) -> dict | None:
        """The attempted topic with the lowest estimate, when it is low enough to matter."""
        weak = [topic for topic in self.store.topics(self.learner_id).values() if topic.level == "needs practice" and topic.lesson_id in self.lessons]
        return self.lessons[min(weak, key=lambda topic: topic.known).lesson_id] if weak else None

    def _suggest(self) -> str:
        """A weak topic first, unless it is the one just done. Otherwise the next new lesson."""
        weak = self._to_practise()
        if weak and weak["id"] != self.lesson["id"]:
            return weak["id"]
        seen = self.store.topics(self.learner_id)
        order = list(self.lessons)
        start = order.index(self.lesson["id"]) + 1 if self.lesson["id"] in order else 0  # a teacher may have removed it
        return next((lesson_id for lesson_id in order[start:] + order[:start] if lesson_id not in seen and lesson_id != self.lesson["id"] and not self.lessons[lesson_id].get("draft")), order[start % len(order)])

    # ---- revision ----

    def _all_questions(self) -> dict[str, tuple[dict, dict]]:
        return {question["id"]: (lesson, question) for lesson in self.lessons.values() for question in lesson["quiz"]}

    def _due(self) -> list[str]:
        return due_now(self.store.evidence(self.learner_id), set(self._all_questions()))

    async def _revise(self) -> AsyncIterator[Line]:
        """A few questions from any lesson, chosen because it is time to remember them again."""
        everything = self._all_questions()
        picked = choose(self.store.evidence(self.learner_id), set(everything))
        if not picked:
            yield Line("There is nothing to revise yet. After you answer some questions, I'll bring them back on the days you need them.")
            yield Line(f"Shall we do {self.lesson['title']} now?")
            self.mode = "hello"
            return
        self.subject_quiz = False
        self.home = self.home or self.lesson
        self.questions = [everything[key][1] for key in picked]
        self._home_of = {key: everything[key][0] for key in picked}
        self.lesson = self._home_of[self.questions[0]["id"]]
        self.mode, self.at, self.right_first_time = "quiz", 0, 0
        self._fresh_question()
        yield Line(f"Let's go over {'one question' if len(picked) == 1 else f'{len(picked)} questions'} from before.")
        async for line in self._ask():
            yield line

    def _back_home(self) -> None:
        self.lesson, self.home, self.mode = self.home, None, "hello"
        self.part = min(self.part, len(self.lesson["parts"]) - 1)

    # ---- quiz ----

    def _subjects(self) -> dict[str, str]:
        return {key: name for key, name in SUBJECT_NAMES.items()
                if any(lesson["subject"] == key and not lesson.get("draft") for lesson in self.lessons.values())}

    async def _pick_subject(self, said: str) -> AsyncIterator[Line]:
        if said in ("cancel", "stop", "go back"):
            self.mode = "hello"
            yield Line("All right. What would you like to learn?")
            return
        available = self._subjects()
        last = CORRECTION.split(re.sub(rf"\b(?:not|don t want) (?:{SUBJECT_WORDS})\b", " ", said))[-1]  # "maths, no, science"
        named = {SUBJECTS[found] for found in re.findall(rf"\b(?:{SUBJECT_WORDS})\b", last)}
        if re.search(r"\b(?:any|anything|whatever|you choose|you pick|don t mind|surprise)\b", last) and not named:
            named = {self.lesson["subject"]}
        if len(named) != 1 or not named <= set(available):
            if named or not (lesson := self._names_lesson(said)):
                yield Line(f"Which subject would you like: {listed(list(available.values()), 'or')}?", "mixed")
                return
            self._open(lesson["id"])
            async for line in self._teach(f"Let's look at {lesson['title']}."):
                yield line
            return
        async for line in self._start_quiz(named.pop()):
            yield line

    def _changes_saved_answer(self, heard: str) -> bool:
        """They want to change the answer that was just saved, but a new question is already here."""
        return self.just_saved and self.pending is None and not (self.mode == "quiz" and self.tried) and bool(WAS_WRONG.search(" ".join(words(heard))))

    async def read_back(self) -> AsyncIterator[Line]:
        """The only thing that a yes can agree to. It must not contain "yes", because the microphone may hear it."""
        async for line in self._said(self._read_back()):
            yield line

    async def _read_back(self) -> AsyncIterator[Line]:
        self.confirming = self.knows_submit = True
        yield Line(f"Submit {LETTERS[self.pending]}, {self.question['choices'][self.pending]}?")

    async def _quiz_turn(self, heard: str, said: str, accept: bool) -> AsyncIterator[Line]:
        """Quiz answers. A choice is only held until it has been submitted, read back and agreed to in a separate turn."""
        choices, asking = self.question["choices"], "?" in heard and not said.startswith("submit")
        if accept and self.pending is not None:
            async for line in self._answer(self.pending):
                yield line
            return
        option = None if asking else settled_choice(said, choices)
        submit = SUBMIT.search(said) and len(said.split()) <= 7 and not (option is not None and command(choices[option]) == said) and (
            self.pending is not None or re.search(r"\b(?:submit|summit)", said))
        if submit and re.search(r"\b(?:not|don t|do not|cancel|wait|no)\b", said):
            yield Line("All right, I haven't submitted anything." + (f" You still have {LETTERS[self.pending]}." if self.pending is not None else ""))
            return
        if submit:
            named = settled_choice(re.sub(r"\b(?:i want to|please|my answer|the answer|answer is|answer)\b ?", "", SUBMIT.sub("", said)).strip(), choices)
            if named is not None and named not in self.tried:
                self.pending = named
            flow = self._read_back() if self.pending is not None else self._plain("Choose an answer first. You can say A, B or C.")
        elif option is not None:
            flow = self._answer_again(option) if self.tried and MISHEARD.search(heard.lower()) else self._check(option)
        elif refused := REFUSED.search(said):
            if self.pending == POSITIONS[refused[1]]:
                self.pending = None
            flow = self._plain("All right, not that one. Which answer would you like?")
        elif WAITS.match(heard.lower().strip()):
            flow = self._plain("Take your time.")  # the choice stays held
        elif said in {"no", "cancel", "cancel answer", "clear", "clear answer", "change my answer", "start over"}:
            self.pending = None
            flow = self._plain("All right. Which answer would you like?")
        elif said in {"repeat", "repeat question", "say that again", "read the question"}:
            flow = self._ask()
        elif said in {"hint", "give me a hint", "help me"}:
            flow = self._hint()
        elif said in {"stop quiz", "stop the quiz", "stop this quiz", "exit quiz", "exit the quiz", "leave quiz", "leave the quiz", "end quiz", "end the quiz", "close quiz", "close the quiz"}:
            flow = self._leave()
        elif said in {"skip", "skip question", "next question"}:
            flow = self._skip()
        elif said in NEARLY_YES or YES.fullmatch(said):
            # A yes that came late, or was not clear, never saves. It gets a new read-back.
            flow = self._read_back() if self.pending is not None else self._plain("Choose an answer first. You can say A, B or C.")
        elif not asking and len(set(re.findall(r"\b(?:option|letter|choice) ([abc])\b", said))) > 1:
            flow = self._plain("Please choose just one answer, like option B.")
        else:
            flow = self._act(heard)
        async for line in flow:
            yield line

    async def _plain(self, text: str) -> AsyncIterator[Line]:
        yield Line(text)

    async def _answer_again(self, option: int) -> AsyncIterator[Line]:
        """Only a wrong first answer can be taken back. The next one counts as "after a hint", because the hint was given."""
        self.store.take_back(self.learner_id, self.question["id"])
        self.tried, self.hinted = [], True
        yield Line("Sorry, I misheard you, so that one doesn't count.")
        async for line in self._check(option):
            yield line

    async def _start_quiz(self, subject: str | None = None) -> AsyncIterator[Line]:
        done = {}
        for row in self.store.evidence(self.learner_id):
            if row["question"]:
                done[row["question"]] = row["right"]
        # Questions answered wrongly last time come first, then new ones, then ones already right.
        def priority(question):
            return {False: 0, None: 1, True: 2}[done.get(question["id"])]

        self.subject_quiz = subject is not None
        if subject:
            # Sample different topics and keep the source for progress attribution.
            pool = [lesson for lesson in self.lessons.values() if lesson["subject"] == subject and not lesson.get("draft")]
            self._home_of = {q["id"]: lesson for lesson in pool for q in lesson["quiz"]}
            self.questions = sorted([min(lesson["quiz"], key=priority) for lesson in pool], key=priority)[:3]
            self.lesson, self.part = self._home_of[self.questions[0]["id"]], 0
        else:
            self.questions = sorted(self.lesson["quiz"], key=priority)
        self.mode, self.at, self.right_first_time = "quiz", 0, 0
        self._fresh_question()
        count = {3: "three", 5: "five"}.get(len(self.questions), str(len(self.questions)))
        yield Line(f"Here are {count} questions. Choose an answer. When you are sure, submit it, and I'll check it with you first.")
        async for line in self._ask():
            yield line

    def _fresh_question(self) -> None:
        self.tried, self.hinted, self.pending, self.confirming, self.graded = [], False, None, False, False

    async def _ask(self) -> AsyncIterator[Line]:
        yield Line(self.question["prompt"], "text:?")
        left = [f"{LETTERS[i]}, {choice}." for i, choice in enumerate(self.question["choices"]) if i not in self.tried]
        for number, choice in enumerate(left):
            yield Line(("Or " if number == len(left) - 1 else "") + choice)

    async def _check(self, option: int) -> AsyncIterator[Line]:
        if option in self.tried or option not in range(len(self.question["choices"])):
            yield Line("You tried that one already. Which other answer would you like?" if option in self.tried else "You can choose A, B or C.")
            return
        self.pending = option
        yield Line(f"{LETTERS[option]}, {self.question['choices'][option]}.{'' if self.knows_submit else ' Will you submit it, or change it?'}")

    async def _answer(self, option: int) -> AsyncIterator[Line]:
        question, self.pending = self.question, None
        if option in self.tried:
            yield Line(f"You tried {question['choices'][option]} already. What about the others?")
            return
        right = option == question["correct"]
        if not self.tried:
            self.store.record(self.learner_id, self.lesson["id"], right, "answer_after_hint" if self.hinted else "answer", question["id"], question["choices"][option])
        chosen, self.just_saved = question["choices"][option], True
        self.graded = right or bool(self.tried)
        if right:
            self.right_first_time += not self.tried
            yield Line(f"{chosen}. {RIGHT[self._turn % len(RIGHT)]}", self._picture(), cheer=True)
            yield Line(question["because"])
        elif not self.tried:
            self.tried.append(option)
            yield Line(f"{chosen}. {WRONG_ONCE[self._turn % len(WRONG_ONCE)]}")
            yield Line(question["hint"])
            yield Line("Have another go.")
            return
        else:
            yield Line(f"It's not {chosen}. The answer is {question['choices'][question['correct']]}.", self._picture())
            yield Line(question["because"])
        async for line in self._advance():
            yield line

    def _picture(self) -> str:
        """The lesson part that shares the most words with the explanation supplies the picture."""
        wanted = set(words(self.question["because"] + " " + self.question["prompt"]))
        return max(self.lesson["parts"], key=lambda part: len(wanted & set(words(part["teach"]))))["scene"]

    def _step(self) -> str:
        """Moves on from a finished question at once, so that an interruption cannot leave it open."""
        if self.at + 1 < len(self.questions):
            self.at += 1
            if self.home or self.subject_quiz:
                self.lesson = self._home_of[self.question["id"]]
            self._fresh_question()
            return "question"
        self._fresh_question()
        if self.home:
            self._back_home()
            return "revised"
        self.mode = "done"
        return "done"

    async def _advance(self) -> AsyncIterator[Line]:
        now = self._step()
        if now == "question":
            yield Line("Next one." if self.at + 1 < len(self.questions) else "Last one.")
            async for line in self._ask():
                yield line
            return
        if now == "revised":
            yield Line(f"That's your revision done. You remembered {self.right_first_time} of {len(self.questions)} on your first try.", "mixed")
            yield Line(f"The ones you knew will come back later, and the others sooner. Shall we carry on with {self.lesson['title']}?")
            return
        yield Line(f"That was the last question. You got {self.right_first_time} of {len(self.questions)} on your first try.", "mixed")
        if self.subject_quiz:
            yield Line("Would you like another quiz or a lesson?")
            return
        topic = self.store.topics(self.learner_id).get(self.lesson["id"])
        if topic and topic.level == "needs practice":
            yield Line("This topic needs a little more practice. Shall we go over it again, or try something new?")
        else:
            yield Line(f"Shall we go on to {self.lessons[self._suggest()]['title']}, or would you like to teach this one back to me?")

    async def _hint(self) -> AsyncIterator[Line]:
        if self.hinted or self.tried:
            wrong = [i for i in range(3) if i != self.question["correct"] and i not in self.tried]
            if len(wrong) == 2:
                keep = sorted((wrong[1], self.question["correct"]))
                yield Line(f"It is not this one: {self.question['choices'][wrong[0]]}. So is it {self.question['choices'][keep[0]]}, or {self.question['choices'][keep[1]]}?")
                return
        self.hinted = True
        yield Line("That's fine. Here is something to think about.")
        yield Line(self.question["hint"])

    async def _skip(self) -> AsyncIterator[Line]:
        yield Line("All right, we'll leave that one.")
        async for line in self._advance():
            yield line

    async def _leave(self) -> AsyncIterator[Line]:
        if self.home:
            self._back_home()
            yield Line(f"No problem, we'll stop there. Shall we carry on with {self.lesson['title']}?", "mixed")
            return
        self.mode, self.pending = "done", None
        yield Line("No problem, we'll stop there.", "mixed")
        yield Line("Would you like to hear the lesson again, or try something different?")

    # ---- teaching it back ----

    async def _start_teach_back(self) -> AsyncIterator[Line]:
        self.mode, self.told = "teach", set()
        yield Line("Now you're the teacher, and I'm the student.", "mixed")
        yield Line(f"Tell me about {self.lesson['title']}, in your own words. Pause as much as you like.")

    async def _teaching_what(self, heard: str) -> str:
        form = {"type": "object", "properties": {"doing": {"type": "string", "enum": ["explaining", "question", "finished", "repeat"]}}, "required": ["doing"]}
        examples = (("roots take in water from the soil", "explaining"), ("um so there are petals and they are colourful", "explaining"), ("that's it", "finished"), ("I can't remember anything else", "finished"),
                    ("what is a petal", "question"), ("hello", "question"), ("what did you say", "repeat"), ("stop", "finished"), ("the stem holds it up I think", "explaining"))
        messages = [{"role": "system", "content": "A student is explaining a lesson aloud to their tutor. Say what the student is doing now: explaining something, asking a question or chatting, finished because they want to stop or remember no more, or asking the tutor to repeat."}]
        for text, doing in examples:
            messages += [{"role": "user", "content": text}, {"role": "assistant", "content": json.dumps({"doing": doing})}]
        return (await self.mind.ask_json(messages + [{"role": "user", "content": heard}], form)).get("doing", "explaining")

    async def _ideas(self, heard: str, parts: list[dict]) -> set[int]:
        """Which parts of the lesson these words correctly explain. Each part is judged alone."""
        form = {"type": "object", "properties": {"verdict": {"type": "string", "enum": ["true", "false", "no fact"]}}, "required": ["verdict"]}
        examples = (("Roots take in water and hold the plant in the soil.", "the roots drink water from the ground", "true"), ("Roots take in water and hold the plant in the soil.", "roots make the food using light", "false"),
                    ("Roots take in water and hold the plant in the soil.", "there were roots and leaves in it", "no fact"), ("Petals are colourful and bring insects.", "roots drink water and um petals have bright colours so bees come", "true"),
                    ("Petals are colourful and bring insects.", "petals are never colourful", "false"), ("Petals are colourful and bring insects.", "it was about petals", "no fact"))
        overlap = scores(heard, [f"{part['name']}. {part['teach']}" for part in parts])
        found = set()
        for n, part in enumerate(parts):
            if overlap[n] < 1.7 or overlap[n] < 0.45 * max(overlap):
                continue  # they did not speak about this part
            messages = [{"role": "system", "content": "A student explains a lesson from memory. Judge only what they say about the topic of the text. true: they state a fact that agrees with the text, in any words. false: they state something the text contradicts. no fact: they only mention the topic."}]
            for text, said, verdict in examples:
                messages += [{"role": "user", "content": f"Text: {text}\nStudent: {said}"}, {"role": "assistant", "content": json.dumps({"verdict": verdict})}]
            raw = await self.mind.ask_json(messages + [{"role": "user", "content": f"Text: {part['teach']}\nStudent: {heard}"}], form)
            if raw.get("verdict") == "true":
                found.add(n)
        return found

    async def _listen_to_lesson(self, heard: str) -> AsyncIterator[Line]:
        parts = self.lesson["parts"]
        doing = await self._teaching_what(heard)
        if doing == "repeat":
            for line in self.last:
                yield line
            return
        if doing == "question":
            async for line in self._talk(heard):
                yield line
            return
        if doing != "finished":
            new = await self._ideas(heard, parts) - self.told
            self.told |= new
            missing = [n for n in range(len(parts)) if n not in self.told]
            if missing:
                if new:
                    yield Line(f"Good, you explained {listed([parts[n]['name'] for n in sorted(new)])}.", parts[min(new)]["scene"])
                    yield Line(f"What can you tell me about {parts[missing[0]]['name']}?")
                else:
                    async for line in self._open_reply(f"The student is teaching the lesson back to you and said: \"{heard}\" If something is wrong, correct it gently. If it is only unclear, say what you understood. One or two short sentences. Do not ask anything.", limit=2):
                        yield line
                    yield Line(f"Try telling me about {parts[missing[0]]['name']}. Or we can stop here.")
                return
        share = len(self.told) / len(parts)
        self.store.record(self.learner_id, self.lesson["id"], share >= READY_FOR_TEACH_BACK, "teach_back", "", f"{len(self.told)} of {len(parts)} ideas")
        self.mode = "done"
        missing = [parts[n]["name"] for n in range(len(parts)) if n not in self.told]
        if not missing:
            yield Line("You explained every part of it. If you can teach it, you know it.", "mixed")
        elif self.told:
            yield Line(f"Thank you, teacher. You explained {listed([parts[n]['name'] for n in sorted(self.told)])}. We can look at {listed(missing)} again.", "mixed")
        else:
            yield Line("That's all right. Teaching is hard. Let's go over it once more together.", "mixed")
        yield Line("What would you like to do now?")

    # ---- progress ----

    async def _progress(self) -> AsyncIterator[Line]:
        subjects = by_subject(self.store.topics(self.learner_id), self.lessons)
        weak_subject, weak_topic = weakest(subjects), self._to_practise()
        strong = [self.lessons[topic.lesson_id]["title"] for subject in subjects for topic in subject.topics if topic.level == "strong"]
        if strong:
            yield Line(f"You are strong in {listed(strong[:3])}.")
        if weak_subject:
            yield Line(f"The subject to work on is {SUBJECT_NAMES[weak_subject.subject]}.")
        if weak_topic:
            self._open(weak_topic["id"])
            self.mode = "hello"
            yield Line(f"The topic to practise is {weak_topic['title']}. Shall we go through it now?")
        elif strong:
            yield Line("Nothing looks weak so far. Shall we try something new?")
        else:
            yield Line("I need to hear a few more answers before I can tell what you are strong or weak in. Shall we do some questions?")


__all__ = ["Tutor", "Line", "MindUnavailable"]
