"""Offline regression with generated speech only, no microphone or saved learner."""
import asyncio
import json
import os
from pathlib import Path

import numpy as np

from server import voice
from server.ears import SpeechDetector, Transcriber, RATE, WINDOW
from server.learner import Store
from server.lessons import load
from server.session import Session
from server.tutor import Tutor
from server import safety


class Offline:
    async def concern(self, text):
        return safety.concern(text)


class Sink:
    def __init__(self):
        self.events = []

    async def send_text(self, text):
        self.events.append(json.loads(text))


async def run():
    if folder := os.getenv("V2L_TEST_VOICES"):
        voice.FOLDER = Path(folder)
    reader, transcriber = voice.Voice(), Transcriber()
    transcriber.load()
    failures = []
    for speaker in ("af_heart", "bm_george"):
        tutor = Tutor(load(), Store(":memory:"), Offline())
        socket = Sink()
        session = Session(socket, tutor, SpeechDetector(), transcriber, None)
        turns = [
            ("Hello", lambda: tutor.mode == "who" and any("Hello" in e.get("text", "") for e in socket.events if e["type"] == "line")),
            ("Open quiz", lambda: tutor.mode == "subject"),
            ("Science", lambda: tutor.mode == "quiz"),
            ("Option B", lambda: tutor.pending == 1 and not tutor.confirming),
            ("Option C", lambda: tutor.pending == 2 and not tutor.confirming),
            ("Submit answer", lambda: tutor.confirming),
            ("Yes", lambda: len(tutor.store.evidence(tutor.learner_id)) == 1 and tutor.tried == [2]),
        ]
        for phrase, valid in turns:
            samples, rate = await reader.prepare(phrase + ".", speaker)
            stream = np.interp(np.arange(0, len(samples), rate / RATE), np.arange(len(samples)), samples)
            stream = np.pad(stream.astype("<i2"), (RATE // 3, RATE * 2))
            socket.events.clear()
            for index in range(0, len(stream), WINDOW):
                await session._audio(stream[index:index + WINDOW].tobytes())
            if session._turn:
                await session._turn
            if session._reply:
                await session._reply
            await session._control('{"type":"quiet"}')
            heard = [e["text"] for e in socket.events if e["type"] == "heard"]
            ok = valid() and (phrase == "Yes" or not tutor.store.evidence(tutor.learner_id))
            print(speaker, phrase, heard, "PASS" if ok else "FAIL", flush=True)
            if not ok:
                failures.append((speaker, phrase))
                break
    if failures:
        raise SystemExit(f"Failed turns: {failures}")


if __name__ == "__main__":
    asyncio.run(run())
