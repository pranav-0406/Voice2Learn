"""One open conversation: joins the microphone, the tutor and the voice over a WebSocket.

From the browser: binary messages are microphone audio (16 kHz, 16-bit, mono). JSON messages
are {type: text, text}, {type: setting, name, value}, {type: open, lesson}, {type: playing, id},
{type: quiet} and {type: mic_off}.
To the browser: JSON messages describe what to show. Each {type: line} with audio is followed
by one binary message holding that line's sound.
"""

from __future__ import annotations

import asyncio
from collections import deque
import json
import logging
import re
import time

import numpy as np

from . import pace, settings
from .ears import Listener
from .mind import MindUnavailable
from . import safety
from .tutor import Line, Tutor, words
from .voice import VoiceUnavailable

logger = logging.getLogger("voice2learn")

# Said while the tutor is talking, these mean "I'm listening", not "stop".
NODS = {"ok", "okay", "yes", "yeah", "yep", "mm", "mmm", "hmm", "hm", "mhm", "uh", "huh", "um", "right", "aha", "ah", "oh", "i", "see"}


SCROLL = re.compile(r"^(please |can you |could you |now )*(scroll|move|page|go)( the (page|screen|list))? (?P<way>up|down)( (a (bit|little)( more)?|more|again|the (page|screen|list)|please))*$|^(please |can you )*(go|scroll|take me)( back)? to the (?P<end>top|bottom)( of the (page|screen|list))?( please)?$")


def is_nod(text: str, playing: str = "") -> bool:
    said = words(text)
    # "Yes" to a question the tutor has just asked is an answer.
    return bool(said) and len(said) <= 3 and set(said) <= NODS and not playing.endswith("?")


ECHO_DELAY = 0.7  # seconds for a sound to leave the speaker, reach the microphone and be noticed as speech
OVERHEARD = 1.0  # a line must have played this long before the turn ended for four of its words to be picked up


def is_echo(text: str, spoken: str) -> bool:
    """The microphone picked up the tutor. Short replies are never treated as echo."""
    said, tutor = words(text), words(spoken)
    if len(said) < 4:
        return False
    pairs = set(zip(tutor, tutor[1:]))
    return sum(pair in pairs for pair in zip(said, said[1:])) / (len(said) - 1) >= 0.7


class Session:
    def __init__(self, socket, tutor: Tutor, detector, transcriber, voice) -> None:
        self.socket, self.tutor, self.transcriber, self.voice = socket, tutor, transcriber, voice
        self.listener = Listener(detector, pause=pace.USUAL)
        self._reply: asyncio.Task | None = None
        self._early: asyncio.Task | None = None
        self._turn: asyncio.Task | None = None
        self._sending = asyncio.Lock()
        self._next_id = 0
        self._lines: dict[int, str] = {}
        self._recent: deque[tuple[float, str]] = deque(maxlen=8)  # when each line began to play
        self._quiet_at = self._began = 0.0  # when the tutor last fell silent, and when the learner last began
        self.settings, self._settings_of = dict(settings.DEFAULTS), None
        self._cut_off = False
        self._sounding = False  # the browser is playing, or is about to
        self._unanswered = ""  # words whose reply had not started when more speech came
        self._missed = 0
        self._pauses: list[float] = []
        self._held = ""  # unfinished words, waiting for the rest
        self._starts = 0  # how many turns have begun
        self._ended = 0.0
        self._gap = 0.0  # the silence between the last two turns

    async def send(self, **message) -> None:
        async with self._sending:
            await self.socket.send_text(json.dumps(message, ensure_ascii=False))

    async def run(self) -> None:
        await self.send(type="view", **self.tutor.view())
        self._begin(self.tutor.start())
        try:
            while True:
                message = await self.socket.receive()
                if message["type"] == "websocket.disconnect":
                    return
                if message.get("bytes") is not None:
                    await self._audio(message["bytes"])
                elif message.get("text"):
                    await self._control(message["text"])
        finally:
            for task in (self._reply, self._early, self._turn):
                if task:
                    task.cancel()

    async def _control(self, raw: str) -> None:
        try:
            message = json.loads(raw)
            kind = message.get("type")
        except (ValueError, AttributeError):
            return
        if kind == "text" and (text := str(message.get("text", "")).strip()[:500]):
            await self._stop_talking()
            await self._respond(text)
        elif kind == "setting" and settings.valid(message.get("name"), message.get("value")):
            await self._set({message["name"]: message["value"]})
        elif kind == "open" and message.get("lesson") in self.tutor.lessons and self.tutor.learner_id:
            await self._stop_talking()
            self._begin(self.tutor.open(message["lesson"]))
        elif kind == "playing":
            self._recent.append((time.monotonic(), self._lines.pop(message.get("id"), "")))
        elif kind == "quiet":
            self._quiet_at = time.monotonic()
            self._sounding = False
            self.listener.guarded = False
        elif kind == "mic_off":
            # Finish the turn that was being spoken, however long this learner's pause is.
            await self._audio(np.zeros(int(16000 * (self.listener.pause + 0.1)), "<i2").tobytes())

    async def _audio(self, data: bytes) -> None:
        samples = np.frombuffer(data[: len(data) // 2 * 2], "<i2").astype(np.float32) / 32768
        for event in self.listener.feed(samples):
            if event.kind == "started":
                self._starts += 1
                self._began = time.monotonic()
                self._gap = self._began - self._ended + self.listener.pause
                await self.send(type="hearing", on=True)
                if self._sounding:
                    await self.send(type="duck")
            elif event.kind == "paused":
                self._early = asyncio.create_task(self._write_down(event.audio))
            elif event.kind == "resumed" and self._early:
                self._early.cancel()
                self._early = None
            elif event.kind == "dropped":
                await self.send(type="hearing", on=False)
                await self.send(type="unduck")
            elif event.kind == "finished":
                self._ended = time.monotonic()
                early, self._early = self._early, None
                before = self._turn
                self._turn = asyncio.create_task(self._finish_turn(event.audio, early, before, event.longest_pause, self._gap, self._began, self._ended - self.listener.pause))

    def _playing_during(self, began: float, ended: float) -> str:
        """What the tutor said aloud while this turn was spoken. Only that can be an echo.
        A learner who says a choice before or after it is read is answering."""
        began -= ECHO_DELAY
        if not self._sounding and self._quiet_at < began:
            return ""
        before = [text for at, text in self._recent if at <= began][-1:]
        return " ".join(before + [text for at, text in self._recent if began < at < ended - OVERHEARD])

    async def _write_down(self, audio: np.ndarray) -> str:
        return await asyncio.to_thread(self.transcriber.write_down, audio, self._topic())

    def _topic(self) -> str:
        """Words likely to be said now. They help recognition with short answers."""
        if self.tutor.mode == "quiz":
            return "A, B, C. " + ". ".join(self.tutor.question["choices"]) + "."
        if self.tutor.mode == "who":
            return ""
        return f"{self.tutor.lesson['title']}. {', '.join(part['name'] for part in self.tutor.lesson['parts'])}."

    async def _finish_turn(self, audio: np.ndarray, early: asyncio.Task | None, before: asyncio.Task | None, longest: float = 0.0, gap: float = 0.0, began: float = 0.0, ended: float = 0.0) -> None:
        if before and not before.done():
            await asyncio.wait([before])
        await self.send(type="hearing", on=False)
        if self._reply and not self._sounding:
            await self.send(type="thinking", on=True)
        try:
            text = await (early or self._write_down(audio))
        except Exception:
            logger.exception("Speech recognition failed")
            await self._problem("Speech recognition stopped working. You can type below, or restart the app.")
            return
        held, self._held = self._held, ""
        if held and not text:
            text = held
        elif held:
            text, longest = f"{held} {text}", max(longest, gap)
        if not text or is_echo(text, self._playing_during(began, ended)):
            await self.send(type="unduck")
            # Say so once when a real attempt was not understood. Stay quiet for noise after that.
            if not text and not self._sounding and not self._busy() and len(audio) > 2.2 * 16000 and self._missed == 0:
                self._missed += 1
                self._begin(self._plain("Sorry, I didn't catch that. Could you say it again?"))
            return
        if self._sounding and is_nod(text, self._recent[-1][1] if self._recent else "") and self.tutor.pending is None:
            await self.send(type="unduck")
            return
        self._missed = 0
        if SCROLL.match(" ".join(words(text))):
            await self.send(type="unduck")
            await self._scroll(text)
            return
        if not held and not self._sounding and pace.unfinished(text):
            # "It's because..." Wait for the rest. If more speech comes, it is joined to this.
            self._held = text
            starts, until = self._starts, time.monotonic() + pace.UNFINISHED_WAIT
            while time.monotonic() < until and self._starts == starts:
                await asyncio.sleep(0.05)
            if self._starts != starts:
                return
            self._held = ""
        # The learner carried on after a pause and before any reply: treat it as one sentence.
        carried_on = bool(self._unanswered) and self._busy() and not self._sounding
        joined = f"{self._unanswered} {text}" if carried_on else text
        self._learn_pace(max(longest, gap) if carried_on else longest)
        await self._stop_talking()
        await self._respond(joined)

    def _learn_pace(self, longest: float) -> None:
        self._pauses = pace.learn(self._pauses, longest)
        if self.tutor.learner_id:
            self.tutor.store.set(self.tutor.learner_id, "pauses", self._pauses)
        self._set_pace()

    def _set_pace(self) -> None:
        self.listener.pause = pace.pace(self._pauses, self.settings["time"] == "long")

    async def _scroll(self, text: str) -> None:
        asked = SCROLL.match(" ".join(words(text)))
        await self.send(type="scroll", to=asked["end"] or asked["way"])

    async def _problem(self, text: str) -> None:
        """Shows what went wrong and says it, for learners who are not looking at the screen."""
        samples = rate = None
        if self.voice:
            try:
                samples, rate = await self.voice.prepare(text, self.settings["voice"], self.settings["speed"])
                self._sounding = self.listener.guarded = True
                self._recent.append((time.monotonic(), text))
            except Exception:
                logger.exception("The voice could not say a problem")
        async with self._sending:
            await self.socket.send_text(json.dumps({"type": "problem", "text": text, "rate": rate, "audio": samples is not None}))
            if samples is not None:
                await self.socket.send_bytes(samples.tobytes())

    def _busy(self) -> bool:
        return self._reply is not None and not self._reply.done()

    async def _stop_talking(self) -> None:
        self._cut_off = self._sounding or self._busy()
        if self._sounding:
            self._quiet_at = time.monotonic()
        if self._reply and not self._reply.done():
            self._reply.cancel()
            await asyncio.wait([self._reply])
        self._sounding = self.listener.guarded = False
        self._lines.clear()
        await self.send(type="stop")

    async def _respond(self, text: str) -> None:
        if SCROLL.match(" ".join(words(text))):
            await self._scroll(text)
            return
        await self.send(type="heard", text=text)
        if self.tutor.mode not in ("who", "teach") and not safety.concern(text) and (wish := settings.asked(text, self.settings)):
            await self._set(wish[0])
            # Something was cut off by the request, so say it again in the new way.
            again = self.tutor.last if self._cut_off else []
            self._begin(self._plain(wish[1], *again))
            return
        self._unanswered = text
        self._begin(self.tutor.hear(text))

    async def _set(self, changes: dict) -> None:
        self.settings |= changes
        if self.tutor.learner_id:
            for name, value in changes.items():
                self.tutor.store.set(self.tutor.learner_id, name, value)
        self._set_pace()
        await self.send(type="settings", **self.settings)

    async def _use_own_settings(self) -> None:
        """Each learner has their own settings, so load them once the tutor knows who this is."""
        if self.tutor.learner_id != self._settings_of:
            self._settings_of = self.tutor.learner_id
            saved = self.tutor.store.settings(self._settings_of)
            self.settings = settings.DEFAULTS | {name: value for name, value in saved.items() if settings.valid(name, value)}
            pauses = saved.get("pauses")
            self._pauses = [float(pause) for pause in pauses if isinstance(pause, (int, float)) and pause >= 0] if isinstance(pauses, list) else []
            self._set_pace()
            await self.send(type="settings", **self.settings)

    async def _plain(self, text: str, *again: Line):
        yield Line(text)
        for line in again:
            yield line

    def _begin(self, lines) -> None:
        self._reply = asyncio.create_task(self._talk(lines))

    async def _talk(self, lines) -> None:
        """Says each line. The next line is prepared while the last one is on its way."""
        queue: asyncio.Queue = asyncio.Queue()
        sounds: list[asyncio.Future] = []
        started = time.perf_counter()

        async def collect() -> None:
            try:
                async for line in lines:
                    # The view is taken now, because the tutor has moved on by the time this is heard.
                    await self._use_own_settings()
                    sound = self.voice.prepare(line.text, self.settings["voice"], self.settings["speed"]) if self.voice else None
                    if sound:
                        sounds.append(sound)
                    await queue.put((line, sound, self.tutor.view()))
            finally:
                await queue.put(None)

        await self.send(type="thinking", on=True)
        collecting = asyncio.create_task(collect())
        first = True
        try:
            while item := await queue.get():
                line, sound, view = item
                samples = rate = None
                if sound:
                    try:
                        samples, rate = await sound
                    except VoiceUnavailable:
                        self.voice = None
                        await self.send(type="no_voice")
                    except Exception:
                        logger.exception("The voice could not say a line")
                self._next_id += 1
                self._lines[self._next_id] = line.text
                if first:
                    logger.info("Reply started after %.2f s", time.perf_counter() - started)
                    first, self._unanswered = False, ""
                    self._sounding = self.listener.guarded = True
                async with self._sending:
                    await self.socket.send_text(json.dumps({"type": "line", "id": self._next_id, "text": line.text, "scene": line.scene, "cheer": line.cheer,
                                                            "view": view, "rate": rate, "audio": samples is not None}, ensure_ascii=False))
                    if samples is not None:
                        await self.socket.send_bytes(samples.tobytes())
            await collecting
        except MindUnavailable:
            logger.warning("The language model did not answer")
            await self._problem("The tutor's language model is not answering. Check that Ollama is running, then speak again.")
        except (asyncio.CancelledError, RuntimeError):
            raise
        except Exception:
            logger.exception("The reply failed")
            await self._problem("Something went wrong with that reply. Please say it again.")
        finally:
            collecting.cancel()
            for sound in sounds:
                sound.cancel()  # after an interruption, the rest is not worth making
        await self.send(type="view", **self.tutor.view())
        await self.send(type="end")
