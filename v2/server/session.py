"""One open conversation: joins the microphone, the tutor and the voice over a WebSocket.

From the browser: binary messages are microphone audio (16 kHz, 16-bit, mono). JSON messages
are {type: text, text}, {type: setting, name, value}, {type: open, lesson}, {type: playing, id},
{type: quiet}, {type: mic_off} and {type: text_mode, on}. Use ?text_mode=1 to start silently.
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
import traceback

import numpy as np

from . import pace, settings
from .ears import Listener
from .mind import MindUnavailable
from . import safety
from .stopping import asks_to_stop
from .tutor import SUBJECTS, SUBJECT_WORDS, Line, Tutor, YES, command, names_choice, words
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
EXPECTED = {"hello", "hi", "yes", "no", "stop", "cancel", "go back", "wait", "help", "repeat", "anything", "you choose"}  # clear replies to "which subject?"
CONFIRM_SECONDS = 45  # Expire the readback, never the selected answer.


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
        self.note = getattr(socket, "note", None) or (lambda what, **details: None)  # only while a test is recorded (diary.py)
        tutor.note = self.note
        self.listener = Listener(detector, pause=pace.USUAL)
        self._reply: asyncio.Task | None = None
        self._early: asyncio.Task | None = None
        self._turn: asyncio.Task | None = None
        self._audio_tasks: set[asyncio.Task] = set()
        self._text_mode = getattr(socket, "query_params", {}).get("text_mode") == "1"
        self._mic_off = False
        self._confirmation: asyncio.Task | None = None
        self._at_start: asyncio.Task | None = None
        self._line_at_start = ""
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
        self._stopped = False  # the learner said "stop", and has not asked for anything since
        self._as_said = ""  # their own words, when only a part of them is acted on
        self._starts = 0  # how many turns have begun
        self._ended = 0.0
        self._gap = 0.0  # the silence between the last two turns

    async def send(self, **message) -> None:
        async with self._sending:
            await self.socket.send_text(json.dumps(message, ensure_ascii=False))

    async def run(self) -> None:
        if getattr(self.socket, "note", None):
            await self.send(type="recording")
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
            tasks = [task for task in (self._reply, self._confirmation, *self._audio_tasks) if task]
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    def _audio_task(self, work) -> asyncio.Task:
        # Earlier transcriptions may still be running when another utterance ends.
        task = asyncio.create_task(work)
        self._audio_tasks.add(task)
        task.add_done_callback(self._audio_tasks.discard)
        return task

    async def _discard_audio(self) -> None:
        # A button press supersedes all unprocessed sound, including a partial "yes".
        for task in self._audio_tasks:
            task.cancel()
        self._early = self._turn = self._at_start = None
        self._held = ""
        self.listener.reset()
        await self.send(type="hearing", on=False)
        await self.send(type="unduck")

    def _cancel_timer(self) -> None:
        if self._confirmation:
            self._confirmation.cancel()
            self._confirmation = None

    def _interpreting_yes(self) -> bool:
        # Tutor.hear consumes the flag before awaiting its safety check, then
        # clears the selection synchronously when grading actually begins.
        return self.tutor.pending is not None and self._busy() and bool(YES.fullmatch(" ".join(words(self._unanswered))))

    async def _expire(self) -> None:
        await asyncio.sleep(CONFIRM_SECONDS)
        self._confirmation = None
        await self._disarm()

    async def _disarm(self) -> None:
        self._cancel_timer()
        if self.tutor.confirming or self._interpreting_yes():
            self.tutor.confirming = False
            if self._sounding or self._busy():
                await self._stop_talking()
            await self.send(type="view", **self.tutor.view())

    async def _control(self, raw: str) -> None:
        try:
            message = json.loads(raw)
            kind = message.get("type")
        except (ValueError, AttributeError):
            return
        about = message.get("question")
        if about and not (self.tutor.mode == "quiz" and self.tutor.question["id"] == about and not self.tutor.graded):
            return  # a button of a question that has already been finished
        if kind == "text" and (text := str(message.get("text", "")).strip()[:500]):
            await self._discard_audio()
            if (text := await self._halt(text)) is None:
                return
            await self._stop_talking()
            await self._respond(text)
        elif kind == "setting" and settings.valid(message.get("name"), message.get("value")):
            await self._disarm()
            await self._set({message["name"]: message["value"]})
        elif kind == "open" and message.get("lesson") in self.tutor.lessons and self.tutor.learner_id:
            await self._discard_audio()
            await self._disarm()
            await self._stop_talking()
            self._begin(self.tutor.open(message["lesson"]))
        elif kind == "playing" and isinstance(message.get("id"), int) and message["id"] in self._lines:
            self._recent.append((time.monotonic(), self._lines.pop(message["id"])))
        elif kind == "quiet":
            self._quiet_at = time.monotonic()
            self._sounding = False
            self.listener.guarded = False
        elif kind == "mic_off" or (kind == "text_mode" and isinstance(message.get("on"), bool)):
            if kind == "text_mode":
                self._text_mode = message["on"]
            self._mic_off = kind == "mic_off" or self._text_mode
            await self._discard_audio()
            await self._disarm()

    async def _audio(self, data: bytes) -> None:
        if self._text_mode or self._mic_off:
            return
        samples = np.frombuffer(data[: len(data) // 2 * 2], "<i2").astype(np.float32) / 32768
        try:
            events = self.listener.feed(samples)
        except Exception:
            logger.exception("Speech detection unavailable")
            self._mic_off = True
            await self._discard_audio()
            await self._disarm()
            await self.send(type="problem", micUnavailable=True,
                            text="I couldn't start listening. You can keep typing or turn the microphone on to try again.")
            return
        for event in events:
            if event.kind == "started":
                self._starts += 1
                if self._interpreting_yes():
                    # A correction arrived during interpretation, before the tutor
                    # consumed the confirmation. Never undo an already saved grade.
                    await self._disarm()
                self._at_start = None if self._sounding or self._busy() else self._confirmation
                self._line_at_start = self._recent[-1][1] if self._sounding and self._recent else ""
                self._began = time.monotonic()
                self._gap = self._began - self._ended + self.listener.pause
                await self.send(type="hearing", on=True)
                if self._sounding:
                    await self.send(type="duck")
            elif event.kind == "paused":
                self._early = self._audio_task(self._write_down_early(event.audio))
            elif event.kind == "resumed" and self._early:
                self._early.cancel()
                self._early = None
            elif event.kind == "dropped":
                await self.send(type="hearing", on=False)
                await self.send(type="unduck")
                if self._busy() and not self._sounding:
                    await self.send(type="thinking", on=True)  # a cough does not stop the reply being made
            elif event.kind == "finished":
                self._ended = time.monotonic()
                early, self._early = self._early, None
                before = self._turn
                self._turn = self._audio_task(self._finish_turn(
                    event.audio, early, before, event.longest_pause, self._gap,
                    self._began, self._ended - self.listener.pause, self._starts, self._at_start,
                    self._line_at_start))

    def _playing_during(self, began: float, ended: float) -> str:
        """What the tutor said aloud while this turn was spoken. Only that can be an echo.
        A learner who says a choice before or after it is read is answering."""
        began -= ECHO_DELAY
        if not self._sounding and self._quiet_at < began:
            return ""
        before = [text for at, text in self._recent if at <= began][-1:]
        return " ".join(before + [text for at, text in self._recent if began < at < ended - OVERHEARD])

    async def _write_down(self, audio: np.ndarray) -> str:
        text = await asyncio.to_thread(self.transcriber.write_down, audio, self._topic())
        return await self._subject_again(audio, text) if self.tutor.mode == "subject" else text

    async def _write_down_early(self, audio: np.ndarray) -> str:
        """Half a second of quiet is enough to act on "stop". Everything else waits for the end of the turn."""
        text = await self._write_down(audio)
        said = " ".join(words(text))
        if self._sounding and asks_to_stop(said, True) is not None and "stop" not in words(self._recent[-1][1] if self._recent else ""):
            self._stopped = True
            await self._stop_talking()
        return text

    async def _halt(self, text: str) -> str | None:
        """Silences the tutor if asked to. Returns what is still to be done, or None if that was all."""
        said, talking = " ".join(words(text)), self._sounding or self._busy() or self._stopped
        if (rest := asks_to_stop(said, talking)) is None:
            if self._stopped and said in {"go on", "continue", "carry on", "keep going", "resume", "start again", "you can go on", "okay go on", "please continue"}:
                self._as_said, text = text, "repeat"  # from the sentence that was cut off
            self._stopped = False
            return text
        if rest:
            self._stopped = False
            self._as_said = text
            await self._stop_talking()
            return rest
        if not talking:
            return "stop"  # already quiet, so the tutor explains what can be done
        await self._disarm()
        await self._stop_talking()
        self._stopped = True
        await self.send(type="heard", text=text)
        await self.send(type="stopped")
        return None

    async def _subject_again(self, audio: np.ndarray, text: str) -> str:
        """A subject said alone is easily misheard ("Maths" as "Mother"). Listen again, now expecting a subject.

        The hint is never used first, because with it breaths and knocks turn into subjects.
        """
        said = command(text)
        if not 0 < len(said.split()) <= 2 or re.search(rf"\b(?:{SUBJECT_WORDS})\b", said) or said in EXPECTED:
            return text
        again = await asyncio.to_thread(self.transcriber.write_down, audio, "Science, maths, English or social science.")
        return again if command(again) in SUBJECTS else text

    def _topic(self) -> str:
        """Words likely to be said now. They help recognition with short answers."""
        if self.tutor.confirming:
            # Neither the answer choices nor the word "yes" should bias the decision.
            return ""
        if self.tutor.mode == "quiz":
            return "A, B, C. " + ". ".join(self.tutor.question["choices"]) + "."
        if self.tutor.mode in ("who", "hello", "choosing", "subject"):
            return ""
        return f"{self.tutor.lesson['title']}. {', '.join(part['name'] for part in self.tutor.lesson['parts'])}."

    async def _finish_turn(self, audio: np.ndarray, early: asyncio.Task | None, before: asyncio.Task | None,
                           longest: float, gap: float, began: float, ended: float,
                           turn: int, at_start: asyncio.Task | None, line_at_start: str) -> None:
        if before and not before.done():
            await asyncio.wait([before])
        await self.send(type="hearing", on=False)
        if keep := getattr(self.socket, "heard_sound", None):
            keep((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())
        waited = time.monotonic()
        if self._reply and not self._sounding:
            await self.send(type="thinking", on=True)
        try:
            text = await (early or self._write_down(audio))
        except Exception:
            logger.exception("Speech recognition failed")
            await self._disarm()
            await self.send(type="unduck")
            await self._problem("Speech recognition stopped working. You can type below, or restart the app.")
            return
        self.note("words", text=text, seconds=round(len(audio) / 16000, 2), wait=round(time.monotonic() - waited, 2), while_speaking=self._sounding)
        held, self._held = self._held, ""
        if held and not text:
            text = held
        elif held:
            text, longest = f"{held} {text}", max(longest, gap)
        spoken = self._playing_during(began, ended)
        said = " ".join(words(text))
        # Unlike a one-word reply, a command copied from the tutor's current
        # instructions can feed the exact same instruction back indefinitely.
        stopping = asks_to_stop(said, self._sounding or self._stopped) is not None and "stop" not in words(spoken)
        command_echo = (said in {"submit", "submit answer", "open quiz", "option a", "option b", "option c"}
                        and f" {said} " in f" {' '.join(words(line_at_start))} ")
        if not text or command_echo or (not stopping and is_echo(text, spoken)):
            self.note("ignored", why="nothing clear" if not text else "sounds like the tutor's own voice", playing=spoken)
            await self.send(type="unduck")
            if not text and at_start and at_start is self._confirmation:
                await self._disarm()
            # Say so once when a real attempt was not understood. Stay quiet for noise after that.
            if not text and not self._sounding and not self._busy() and len(audio) > 2.2 * 16000 and self._missed == 0:
                self._missed += 1
                self._begin(self._plain("Sorry, I didn't catch that. Could you say it again?"))
            return
        if self.tutor.confirming and YES.fullmatch(said) and turn != self._starts:
            # More speech followed while this was being written down. It may take the yes back.
            self.note("ignored", why="a yes followed by more speech")
            await self.send(type="unduck")
            await self._disarm()
            return
        if self.tutor.confirming and YES.fullmatch(said) and (not at_start or at_start is not self._confirmation):
            # Said over the read-back, before the choice was heard. Read it back again instead of
            # saving it or staying silent.
            self.note("ignored", why="a yes said over the read-back")
            self._cancel_timer()
            await self._stop_talking()
            await self.send(type="heard", text=text)
            self._begin(self.tutor.read_back())
            return
        answers = self.tutor.mode == "quiz" and names_choice(command(text), self.tutor.question["choices"]) is not None  # "see" is C, "right" may be a choice
        if self._sounding and not answers and is_nod(text, self._recent[-1][1] if self._recent else "") and self.tutor.pending is None:
            self.note("ignored", why="a nod while the tutor talks")
            await self.send(type="unduck")
            return
        self._missed = 0
        if (text := await self._halt(text)) is None:
            return
        if SCROLL.match(" ".join(words(text))):
            await self.send(type="unduck")
            await self._scroll(text)
            return
        if not held and not self._sounding and pace.unfinished(text):
            # "It's because..." Wait for the rest. If more speech comes, it is joined to this.
            self._held = text
            await self.send(type="thinking", on=False)  # it is waiting for the learner
            starts, until = self._starts, time.monotonic() + pace.UNFINISHED_WAIT
            while time.monotonic() < until and self._starts == starts:
                await asyncio.sleep(0.05)
            if self._starts != starts:
                return
            self._held = ""
        # The learner carried on after a pause and before any reply: treat it as one sentence.
        carried_on = self.tutor.mode != "quiz" and bool(self._unanswered) and self._busy() and not self._sounding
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
        await self._disarm()
        asked = SCROLL.match(" ".join(words(text)))
        await self.send(type="scroll", to=asked["end"] or asked["way"])

    async def _problem(self, text: str) -> None:
        """Shows what went wrong and says it, for learners who are not looking at the screen."""
        samples = rate = None
        if self.voice and not self._text_mode:
            try:
                samples, rate = await self.voice.prepare(text, self.settings["voice"], self.settings["speed"])
                self._sounding = self.listener.guarded = True
                self._recent.append((time.monotonic(), text))
            except Exception:
                logger.exception("The voice could not say a problem")
        async with self._sending:
            await self.socket.send_text(json.dumps({"type": "problem", "text": text, "rate": rate, "audio": samples is not None, "textOnly": self._text_mode}))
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
        if self._cut_off:
            await self.send(type="view", **self.tutor.view())

    async def _respond(self, text: str) -> None:
        if SCROLL.match(" ".join(words(text))):
            await self._scroll(text)
            return
        await self.send(type="heard", text=self._as_said or text)
        self._as_said = ""
        if self.tutor.mode not in ("who", "teach") and not safety.concern(text) and (wish := settings.asked(text, self.settings)):
            await self._disarm()
            await self._set(wish[0])
            # Something was cut off by the request, so say it again in the new way.
            again = self.tutor.last if self._cut_off else []
            self._begin(self._plain(wish[1], *again))
            return
        # A quick button or typed "yes" before the readback was even sent
        # cannot stand in for an answer to it.
        if self.tutor.confirming and not self._confirmation:
            await self._disarm()
        self._cancel_timer()
        self._unanswered = text
        self._begin(self.tutor.hear(text))

    async def _set(self, changes: dict) -> None:
        self.settings |= changes
        if changes.get("time") == "normal":
            self._pauses = []  # "answer faster" also forgets the long pauses learned so far
            if self.tutor.learner_id:
                self.tutor.store.set(self.tutor.learner_id, "pauses", [])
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
                    sound = self.voice.prepare(line.text, self.settings["voice"], self.settings["speed"]) if self.voice and not self._text_mode else None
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
                if not self._text_mode:
                    self._lines[self._next_id] = line.text
                if first:
                    logger.info("Reply started after %.2f s", time.perf_counter() - started)
                    self.note("reply_started", after=round(time.perf_counter() - started, 2))
                    first, self._unanswered = False, ""
                    self._sounding = self.listener.guarded = not self._text_mode
                async with self._sending:
                    await self.socket.send_text(json.dumps({"type": "line", "id": self._next_id, "text": line.text, "scene": line.scene, "cheer": line.cheer,
                                                            "view": view, "rate": rate, "audio": samples is not None, "textOnly": self._text_mode}, ensure_ascii=False))
                    if samples is not None:
                        await self.socket.send_bytes(samples.tobytes())
                if self.tutor.confirming and not self._confirmation:
                    self._confirmation = asyncio.create_task(self._expire())
            await collecting
        except MindUnavailable:
            logger.warning("The language model did not answer")
            await self._problem("The tutor's language model is not answering. Check that Ollama is running, then speak again.")
        except (asyncio.CancelledError, RuntimeError):
            raise
        except Exception:
            logger.exception("The reply failed")
            self.note("error", text=traceback.format_exc()[-1500:])
            await self._problem("Something went wrong with that reply. Please say it again.")
        finally:
            collecting.cancel()
            for sound in sounds:
                sound.cancel()  # after an interruption, the rest is not worth making
        await self.send(type="view", **self.tutor.view())
        await self.send(type="end")
