"""Works out what the learner means, using the language model on this computer (Ollama).

There are separate jobs, because a small model does each better alone:
  decide()  reads the learner's words and picks one thing that can happen at this moment.
            For a quiz answer it then finds the choice they meant without showing the model the
            question. Shown the question, a small model tends to report the right answer
            instead of the one the learner gave.
  speak()   writes the spoken reply when the learner said or asked something open.

The model never marks an answer and never moves the lesson. tutor.py does both, so those
rules can be tested without a model.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
import json
import os
import re

import httpx

from . import safety

MODEL = os.environ.get("V2L_MODEL", "gemma3:4b")
OLLAMA = os.environ.get("V2L_OLLAMA", "http://127.0.0.1:11434")


@dataclass(frozen=True)
class Meaning:
    action: str
    option: int | None = None


class MindUnavailable(Exception):
    """The local language model did not answer."""


# What can happen at each moment, described for the model. It can only pick from these.
ACTIONS = {
    "talk": "says anything else: a greeting, chat, a feeling, a request to wait, or a what, why, how or is-it question about any topic",
    "next": "wants to start or carry on, or gives an example or answer to the question you asked",
    "back": "wants the part before this one",
    "repeat": "did not hear you, or wants your last words said again",
    "simpler": "says they do not understand or are lost, or asks for an easier explanation",
    "start_quiz": "wants you to ask them questions, or wants a quiz or test",
    "teach_back": "wants to explain the lesson to you in their own words",
    "change_lesson": "wants a different lesson, topic, chapter or subject, or a list of what there is",
    "revise": "wants to revise, meaning a mix of old questions from earlier days",
    "progress": "asks how they are doing, what they are weak or strong in, or what to practise",
    "choose": "gives an answer by its letter, its position, its words or its meaning, right or wrong, or agrees with the choice you just offered",
    "unsure_choice": "leans towards one choice but asks or doubts, such as maybe, is it, could it be",
    "hint": "does not know, is stuck, or wants help or the answer",
    "skip": "wants to leave this question and go to another",
    "stop": "wants to leave this activity and go back to the lesson",
}
POSSIBLE = {
    "hello": ("next", "repeat", "start_quiz", "revise", "change_lesson", "progress", "talk"),
    "lesson": ("next", "back", "repeat", "simpler", "start_quiz", "teach_back", "revise", "change_lesson", "progress", "talk"),
    "quiz": ("choose", "unsure_choice", "hint", "repeat", "skip", "stop", "talk"),
    "done": ("next", "repeat", "simpler", "start_quiz", "teach_back", "revise", "change_lesson", "progress", "talk"),
}
# Worked examples about other topics, so the model learns the pattern and not the answers.
LESSON_EXAMPLES = (
    ("hello there", "talk"), ("hello", "talk"), ("what will you teach me", "talk"), ("that was nice", "talk"), ("what does sap mean", "talk"), ("what does photosynthesis mean", "talk"), ("um a a mango tree", "next"), ("is a mushroom a plant?", "talk"),
    ("ok go on", "next"), ("huh say that once more", "repeat"), ("I'm lost, that was hard", "simpler"), ("why are leaves green", "talk"),
    ("no no the earlier bit", "back"), ("ask me some questions", "start_quiz"), ("could you test me on this", "start_quiz"), ("let me tell you what I learned", "teach_back"),
    ("can we do maths instead", "change_lesson"), ("which subject am I bad at", "progress"), ("can we go over the old ones again", "revise"), ("tell me the part about stems again", "talk"), ("wait a second", "talk"),
    ("what is the difference between a root and a stem", "talk"), ("a rose", "next"), ("good evening", "talk"), ("I ate a carrot today", "next"), ("tell me about seeds", "talk"),
    ("can you give me some questions please", "start_quiz"), ("can you tell me what a petal is", "talk"), ("wait what is pollen", "talk"), ("I liked that", "talk"),
)
QUIZ_EXAMPLE = 'Question: "Which part of a plant takes in water?" A) Flower B) Leaf C) Root'
QUIZ_EXAMPLES = (
    ("root", "choose"), ("um the the first one", "choose"), ("bee", "choose"), ("the bit under the ground", "choose"), ("flower", "choose"),
    ("could it be the leaf", "unsure_choice"), ("is it the first one", "unsure_choice"), ("no idea", "hint"),
    ("hi", "talk"), ("what is a root", "talk"), ("what's a leaf", "talk"), ("what was the question", "repeat"), ("tell me the answer", "hint"),
    ("leave it, next question", "skip"), ("I want to stop the test", "stop"), ("sorry I meant the leaf", "choose"), ("because it is colourful", "choose"),
)
MATCH_EXAMPLES = (
    ("A) Flower B) Leaf C) Root", "the bit under the ground", "C"), ("A) Tall B) Short C) Round", "it isn't tall at all, it's tiny", "B"),
    ("A) It eats grass B) It can fly C) It lives in water", "because it has wings", "B"), ("A) Tall B) Short C) Round", "like a ball", "C"),
    ("A) Flower B) Leaf C) Root", "the pretty colourful part", "A"), ("A) Tall B) Short C) Round", "purple", "none"),
)
SOUNDS_LIKE = {"a": 0, "ay": 0, "eh": 0, "b": 1, "be": 1, "bee": 1, "c": 2, "see": 2, "sea": 2}
GREETINGS = {"hello", "hi", "hey", "there", "good", "morning", "afternoon", "evening", "namaste", "vanakkam", "teacher"}
PLACES = {"first": 0, "second": 1, "middle": 1, "third": 2, "last": 2}
SMALL_WORDS = set("a an and are at by for from in is it its of on or that the their they this to with you your be do does not no so i he she was were than".split())


def said_plainly(heard: str, choices: list[str]) -> int | None:
    """The choice the learner named by letter, place or its own words, when only one fits."""
    # "no wait, I mean the second" takes something back. It does not reject the second.
    plain = re.sub(r"\b(no|wait|sorry|oh)\b[ ,.]*(?=(no|wait|sorry|oh|i mean|i meant)\b)", "", heard.lower())
    plain = re.sub(r"^\W*no\b[ ,.]+(?!not\b)(?=\w)", "", plain)
    said = re.findall(r"[a-z0-9]+", plain)
    if said and len(said) <= 2 and said[-1] in SOUNDS_LIKE and set(said[:-1]) <= {"option", "um", "uh", "answer", "letter", *SOUNDS_LIKE}:
        return SOUNDS_LIKE[said[-1]]
    letters = [SOUNDS_LIKE[after] for word, after in zip(said, said[1:]) if word in ("option", "answer", "letter") and after in SOUNDS_LIKE]
    if letters and not {"not", "don", "didn"} & set(said):
        return letters[-1]
    refusing = {"not", "no", "don", "isn", "doesn", "nor"} & set(said)
    if refusing and not (refusing == {"no"} and any(" no " in f" {choice.lower()} " for choice in choices)):
        return None  # "not the first one" needs understanding, not matching
    places = {PLACES[word] for word in said if word in PLACES}
    if len(places) == 1 and ({"one", "option", "choice", "answer"} & set(said) or len(said) <= 2):
        return places.pop()
    keys = [set(re.findall(r"[a-z0-9]+", choice.lower())) - SMALL_WORDS for choice in choices]
    own = [key - set().union(*(other for other in keys if other is not key)) for key in keys]
    share = [len(words & set(said)) / len(words) if words else 0 for words in own]
    best = max(range(len(share)), key=share.__getitem__)
    return best if share[best] >= 0.5 and sum(value > 0 for value in share) == 1 else None


def describe(state: dict) -> str:
    """The moment in plain words. `state` comes from Tutor.situation()."""
    if state["mode"] == "hello":
        return f"You just greeted the student and offered to start the lesson \"{state['lesson']}\"."
    if state["mode"] == "lesson":
        return f"You just explained \"{state['name']}\" and asked: \"{state['ask']}\""
    if state["mode"] == "quiz":
        choices = " ".join(f"{letter}) {choice}" for letter, choice in zip("ABC", state["choices"]))
        text = f'Question: "{state["prompt"]}" {choices}'
        if state["pending"] is not None:
            text += f' You just asked: "Is {"ABC"[state["pending"]]} your answer?"'
        return text
    return f"The lesson \"{state['lesson']}\" is finished. You offered questions, another lesson, or going over it again."


def decision_messages(heard: str, state: dict) -> list[dict]:
    mode = state["mode"]
    menu = "\n".join(f"- {name}: the student {ACTIONS[name]}" for name in POSSIBLE[mode])
    system = (
        "A Class 6 student is talking with a voice tutor. Their words come from speech recognition, so they can hold "
        "stutters, repeats and misheard words. Decide what the student wants. Pick one action:\n" + menu
    )
    messages = [{"role": "system", "content": system}]
    if mode == "quiz":
        for words, action in QUIZ_EXAMPLES:
            messages += [{"role": "user", "content": f"{QUIZ_EXAMPLE}\nStudent: {words}"},
                         {"role": "assistant", "content": json.dumps({"action": action})}]
    else:
        for words, action in LESSON_EXAMPLES:
            if action in POSSIBLE[mode]:
                messages += [{"role": "user", "content": f"You just explained \"Plants\" and asked: \"Can you name a plant?\"\nStudent: {words}"},
                             {"role": "assistant", "content": json.dumps({"action": action})}]
    messages.append({"role": "user", "content": f"{describe(state)}\nStudent: {heard}"})
    return messages


def decision_format(mode: str) -> dict:
    return {"type": "object", "properties": {"action": {"type": "string", "enum": list(POSSIBLE[mode])}}, "required": ["action"]}


def spoken(text: str) -> str:
    """Drops anything that should not be read aloud."""
    text = re.sub(r"[*_#`{}\[\]<>|]", "", text).replace("“", "").replace("”", "").replace('"', "")
    text = re.sub(r"[\U0001F000-\U0001FFFF\u2600-\u27BF\uFE0F]", "", text)
    return " ".join(text.split())


class Mind:
    def __init__(self, client: httpx.AsyncClient | None = None, model: str = MODEL) -> None:
        self.model = model
        self._client = client or httpx.AsyncClient(base_url=OLLAMA, timeout=25, trust_env=False)

    def _body(self, messages: list[dict], stream: bool, longest: int, warmth: float) -> dict:
        return {"model": self.model, "messages": messages, "stream": stream, "think": False, "keep_alive": "30m",
                "options": {"temperature": warmth, "num_ctx": 4096, "num_predict": longest}}

    async def ask_json(self, messages: list[dict], form: dict, longest: int = 40, timeout: float = 25) -> dict:
        body = self._body(messages, False, longest, 0) | {"format": form}
        try:
            reply = await self._client.post("/api/chat", json=body, timeout=timeout)
            reply.raise_for_status()
            return json.loads(reply.json()["message"]["content"])
        except (httpx.HTTPError, KeyError, ValueError) as error:
            raise MindUnavailable(type(error).__name__) from error

    async def decide(self, heard: str, state: dict, timeout: float = 25) -> Meaning:
        mode = state["mode"]
        if set(re.findall(r"[a-z]+", heard.lower())) <= GREETINGS and timeout < 100:
            return Meaning("talk")
        raw = await self.ask_json(decision_messages(heard, state), decision_format(mode), timeout=timeout)
        action = raw.get("action") if raw.get("action") in POSSIBLE[mode] else "talk"
        if action not in ("choose", "unsure_choice"):
            return Meaning(action)
        option = said_plainly(heard, state["choices"])
        if option is None and state["pending"] is not None and await self._agrees(heard):
            return Meaning("choose", state["pending"])
        if option is None:
            option = await self._which(heard, state["choices"])
        return Meaning(action, option) if option is not None else Meaning("talk")

    async def concern(self, heard: str) -> str | None:
        """danger, unsure, sad, unsuitable, private or None. The lists in safety.py work without the model."""
        if (found := safety.concern(heard)) or not safety.worth_asking(heard):
            return found
        try:
            return safety.second(heard, (await self.ask_json(*safety.messages(heard), timeout=8)).get("kind"))
        except MindUnavailable:
            return None

    async def _agrees(self, heard: str) -> bool:
        examples = (("yes", True), ("yeah that one", True), ("I think so", True), ("no the other one", False), ("wait, the leaf", False), ("sure", True), ("hmm no", False))
        messages = [{"role": "system", "content": "A tutor asked a student: is that your answer? Say whether the student agreed."}]
        for words, agrees in examples:
            messages += [{"role": "user", "content": words}, {"role": "assistant", "content": json.dumps({"agrees": agrees})}]
        form = {"type": "object", "properties": {"agrees": {"type": "boolean"}}, "required": ["agrees"]}
        return (await self.ask_json(messages + [{"role": "user", "content": heard}], form)).get("agrees") is True

    async def _which(self, heard: str, choices: list[str]) -> int | None:
        """The choice closest in meaning to the learner's words. The question is left out on purpose."""
        messages = [{"role": "system", "content": "Match what a student said to the choice that means the same. The choice may be false. Do not judge it. Use none if no choice means what they said."}]
        for options, words, letter in MATCH_EXAMPLES:
            messages += [{"role": "user", "content": f"{options}\nStudent: {words}"}, {"role": "assistant", "content": json.dumps({"choice": letter})}]
        listed = " ".join(f"{letter}) {choice}" for letter, choice in zip("ABC", choices))
        form = {"type": "object", "properties": {"choice": {"type": "string", "enum": ["A", "B", "C", "none"]}}, "required": ["choice"]}
        raw = await self.ask_json(messages + [{"role": "user", "content": f"{listed}\nStudent: {heard}"}], form)
        return {"A": 0, "B": 1, "C": 2}.get(raw.get("choice"))

    async def speak(self, system: str, request: str) -> AsyncIterator[str]:
        """Yields the reply sentence by sentence, so speech can start before it is complete."""
        body = self._body([{"role": "system", "content": system}, {"role": "user", "content": request}], True, 110, 0.4)
        waiting = ""
        try:
            async with self._client.stream("POST", "/api/chat", json=body) as reply:
                reply.raise_for_status()
                async for line in reply.aiter_lines():
                    if not line:
                        continue
                    part = json.loads(line)
                    waiting += part.get("message", {}).get("content", "")
                    while found := re.search(r"[.!?][\"”']?\s", waiting):
                        sentence, waiting = waiting[: found.end()], waiting[found.end():]
                        if clean := spoken(sentence):
                            yield clean
                    if part.get("done"):
                        # A reply that was cut off mid-sentence is not worth hearing.
                        if part.get("done_reason") == "length":
                            waiting = ""
                        break
        except (httpx.HTTPError, ValueError) as error:
            raise MindUnavailable(type(error).__name__) from error
        if clean := spoken(waiting):
            yield clean

    async def warm(self) -> None:
        """Loads the model. The first load after starting the laptop can take over half a minute."""
        await self.decide("hello", {"mode": "hello", "lesson": "Plants"}, timeout=180)
