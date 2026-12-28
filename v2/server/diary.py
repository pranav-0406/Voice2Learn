"""A record of one test conversation, to find out what went wrong. Off unless test.cmd starts the app.

It is written only to the `recordings` folder on this computer, which Git ignores. Words that the tutor keeps
private, such as a child saying they are hurt, are left out. Sound is kept only when that was chosen as well.
"""
from __future__ import annotations

import json
import os
import time
import wave
from datetime import datetime
from pathlib import Path

FOLDER = Path(__file__).parents[1] / "recordings"
SCREEN = ("mode", "lesson", "part", "learner_id", "practice")
QUIETLY = {"duck", "unduck", "resume", "recording"}  # nothing to learn from these


def wanted() -> str:
    """"" (off), "text" or "sound"."""
    chosen = os.environ.get("V2L_RECORD", "")
    return chosen if chosen in ("text", "sound") else ""


def shown(view: dict) -> dict:
    question = view.get("question") or {}
    return {name: view.get(name) for name in SCREEN} | (
        {"question": {name: question.get(name) for name in ("id", "number", "pending", "confirming", "tried", "graded")}} if question else {})


class Diary:
    """Also stands in for the socket, so everything that reaches or leaves the page is seen in one place."""

    def __init__(self, socket, sound: bool = False, folder: Path | None = None) -> None:
        self.socket, self.sound = socket, sound
        self.folder = (folder or FOLDER) / datetime.now().strftime("%Y-%m-%d %H.%M.%S")
        while self.folder.exists():
            self.folder = self.folder.with_name(self.folder.name + "+")
        self.folder.mkdir(parents=True)
        self.began, self.clips = time.monotonic(), 0
        self.turn: list[dict] = []  # not written until it is known that the turn is not private
        self.clip: tuple[str, bytes] | None = None

    def __getattr__(self, name):
        return getattr(self.socket, name)

    def note(self, what: str, **details) -> None:
        self.turn.append({"at": round(time.monotonic() - self.began, 2), "what": what, **details})

    def heard_sound(self, samples: bytes) -> None:
        if self.sound:
            self.write()
            self.clips += 1
            self.clip = (f"{self.clips:03}.wav", samples)
            self.note("clip", file=self.clip[0], seconds=round(len(samples) / 32000, 2))

    def write(self) -> None:
        with open(self.folder / "conversation.jsonl", "a", encoding="utf8") as file:
            file.writelines(json.dumps(entry, ensure_ascii=False) + "\n" for entry in self.turn)
        if self.clip:
            with wave.open(str(self.folder / self.clip[0]), "wb") as file:
                file.setnchannels(1); file.setsampwidth(2); file.setframerate(16000)
                file.writeframes(self.clip[1])
        self.turn, self.clip = [], None

    def forget(self) -> None:
        self.turn, self.clip = [], None
        self.note("private", text="These words were not recorded.")

    async def send_text(self, text: str) -> None:
        await self.socket.send_text(text)
        message = json.loads(text)
        kind, view = message.get("type"), message.get("view") or (message if message.get("type") == "view" else {})
        if view.get("in_confidence"):
            self.forget()
        elif kind == "line":
            self.note("said", text=message["text"], screen=shown(view))
        elif kind == "view":
            self.note("view", screen=shown(view))
        elif kind not in QUIETLY:
            self.note(kind, **{name: value for name, value in message.items() if name != "type"})
        if kind == "end":
            self.write()

    async def receive(self) -> dict:
        message = await self.socket.receive()
        if message.get("text"):
            try:
                sent = json.loads(message["text"])
                self.note("page", **{f"page_{name}": value for name, value in sent.items()})
            except (ValueError, AttributeError):
                pass
        return message
