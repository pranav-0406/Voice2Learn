"""Isolated websocket turn tests. No speech models, devices or learner database."""

import asyncio
import json

import numpy as np
import pytest

from server import session
from server.learner import Store
from server.lessons import load
from server.session import Session
from server.tutor import Line, Tutor


class Socket:
    def __init__(self, keyboard):
        self.query_params = {"text_mode": "1"} if keyboard else {}
        self.sent = []

    async def send_text(self, message):
        self.sent.append(json.loads(message))


class Detector:
    def reset(self):
        pass

    def __call__(self, window):
        return float(window[0] > 0)


class Quiz:
    mode, learner_id, pending, confirming = "quiz", None, 1, False
    question = {"choices": ["Solid", "Liquid", "Gas"]}

    def __init__(self):
        self.heard = []
        self.saved = 0

    def view(self):
        return {"pending": self.pending, "confirming": self.confirming}

    async def hear(self, text):
        self.heard.append(text)
        if text == "yes" and self.confirming:
            self.saved += 1
        self.confirming = text == "submit answer"
        yield Line("Submit answer B?" if self.confirming else "Done.")

    async def read_back(self):
        self.confirming = True
        yield Line("Submit answer B?")


def make(keyboard=False):
    return Session(Socket(keyboard), Quiz(), Detector(), None, None)


async def send(s, kind, **values):
    await s._control(json.dumps({"type": kind, **values}))


async def type_in(s, text):
    await send(s, "text", text=text)
    await s._reply


async def speak(s, text, gate=None):
    async def transcribe(audio):
        if gate:
            await gate.wait()
        return text

    s._write_down = transcribe
    # One short, detected utterance followed by endpoint silence.
    await s._audio(np.full(4096, 12000, "<i2").tobytes() + bytes(48000))
    if gate:
        await asyncio.sleep(0)
    else:
        await s._turn
        if s._reply:
            await s._reply


def test_keyboard_mode_skips_synthesis_and_accepts_an_explicit_confirmation():
    async def example():
        s = make(keyboard=True)
        s.voice = object()  # any attempt to prepare sound fails
        await type_in(s, "submit answer")
        line = next(m for m in s.socket.sent if m["type"] == "line")
        assert line["textOnly"] and not line["audio"] and not s._sounding
        await type_in(s, "yes")
        assert s.tutor.saved == 1
        await send(s, "text_mode", on=False)
        assert not s._text_mode

    asyncio.run(example())


def test_missing_detector_does_not_prevent_typing(monkeypatch):
    from server import main

    attempts = []

    def missing():
        attempts.append(True)
        raise FileNotFoundError("Model missing")

    monkeypatch.setattr(main, "SpeechDetector", missing)

    async def example():
        s = Session(Socket(True), Quiz(), main.LazyDetector(), None, None)
        await type_in(s, "option B")
        assert not attempts
        await send(s, "text_mode", on=False)
        await s._audio(bytes(1024))
        await s._audio(bytes(1024))
        assert attempts == [True] and s.socket.sent[-1]["micUnavailable"]
        await type_in(s, "option A")
        assert s.tutor.heard == ["option B", "option A"]

    asyncio.run(example())


def test_short_replies_reach_the_tutor_and_an_echo_cannot_submit():
    async def example():
        s = make()
        for response in ["hello", "open quiz", "science", "option B"]:
            await speak(s, response)
            await send(s, "quiet")
        assert s.tutor.heard == ["hello", "open quiz", "science", "option B"]
        s._begin(s._plain("Say submit answer when ready."))
        await s._reply
        await send(s, "playing", id=s._next_id)
        await speak(s, "submit answer")
        assert not s.tutor.confirming
        await send(s, "quiet")
        await speak(s, "submit answer")
        assert s.tutor.confirming and s._topic() == ""
        await send(s, "quiet")
        await speak(s, "yes")
        assert s.tutor.saved == 1

    asyncio.run(example())


@pytest.mark.parametrize("interrupt", ["mic_off", "text", "setting", "unrecognized", "too_early", "resumed"])
def test_no_late_confirmation_on_interrupt(interrupt):
    async def example():
        s = make()
        await type_in(s, "submit answer")
        if interrupt == "too_early":
            await speak(s, "yes")
        else:
            await send(s, "quiet")
            if interrupt == "unrecognized":
                await speak(s, "")
            else:
                gate = asyncio.Event()
                await speak(s, "yes", gate)
                pending = s._turn
                if interrupt == "resumed":
                    await s._audio(np.full(4096, 12000, "<i2").tobytes())
                elif interrupt == "text":
                    await type_in(s, "option A")
                elif interrupt == "setting":
                    await send(s, "setting", name="text", value="large")
                else:
                    await send(s, interrupt)
                gate.set()
                await asyncio.wait([pending])
                await s._reply
        assert s.tutor.saved == 0 and s.tutor.pending == 1
        if interrupt == "too_early":
            # It is read back again, and only a yes after that one saves.
            assert s.tutor.confirming
            await send(s, "quiet")
            await speak(s, "yes")
            assert s.tutor.saved == 1
        else:
            assert not s.tutor.confirming

    asyncio.run(example())


def test_confirmation_expires_without_losing_the_selection(monkeypatch):
    monkeypatch.setattr(session, "CONFIRM_SECONDS", 0)

    async def example():
        s = make(keyboard=True)
        await type_in(s, "submit answer")
        if s._confirmation:
            await s._confirmation
        assert s.socket.sent[-1] == {"type": "view", "pending": 1, "confirming": False}
        await type_in(s, "yes")
        assert s.tutor.saved == 0

    asyncio.run(example())


def test_new_speech_during_interpretation_prevents_a_late_grade():
    class Mind:
        async def concern(self, text):
            if text == "yes":
                started.set()
                await resume.wait()

    async def example():
        tutor = Tutor(load(), Store(":memory:"), Mind())
        s = Session(Socket(False), tutor, Detector(), None, None)
        for response in ["hello", "open quiz", "science", "option B", "submit answer"]:
            await speak(s, response)
            await send(s, "quiet")
        assert tutor.confirming and tutor.pending == 1
        await send(s, "text", text="yes")
        await asyncio.wait_for(started.wait(), timeout=1)
        await s._audio(np.full(4096, 12000, "<i2").tobytes())
        resume.set()
        await asyncio.wait([s._reply])
        assert not tutor.confirming and tutor.pending == 1
        assert tutor.store.evidence(tutor.learner_id) == []

    started, resume = asyncio.Event(), asyncio.Event()
    asyncio.run(example())


def test_a_button_of_a_finished_question_does_nothing():
    async def example():
        s = make(keyboard=True)
        s.tutor.question = s.tutor.question | {"id": "new"}
        s.tutor.graded = False
        await send(s, "text", text="option A", question="old")
        assert s.tutor.heard == [] and s._reply is None
        await send(s, "text", text="option A", question="new")
        await s._reply
        assert s.tutor.heard == ["option A"]
        s.tutor.graded = True
        await send(s, "text", text="yes", question="new")
        assert s.tutor.heard == ["option A"]

    asyncio.run(example())


@pytest.mark.parametrize("said", ["see", "C", "Gas."])
def test_an_answer_said_over_the_tutor_is_not_taken_for_a_nod(said):
    async def example():
        s = make()
        s.tutor.pending = None
        s._begin(s._plain("Which state of matter fills its whole container?"))
        await s._reply
        await send(s, "playing", id=s._next_id)
        await speak(s, said)
        assert s.tutor.heard == [said]

    asyncio.run(example())


def test_answering_faster_forgets_the_long_pauses():
    async def example():
        s = make()
        s._pauses = [2.4, 2.4, 2.4]
        s._set_pace()
        assert s.listener.pause > 2
        await s._set({"time": "normal"})
        assert s.listener.pause == 1.3

    asyncio.run(example())


def test_a_cough_does_not_hide_that_a_reply_is_being_made():
    async def example():
        s = make()
        thinking = asyncio.Event()

        async def slow():
            await thinking.wait()
            yield Line("Done.")
        s._begin(slow())
        await asyncio.sleep(0)
        await s._audio(np.full(512, 12000, "<i2").tobytes() + bytes(48000))  # too short to be speech
        assert s._turn is None and s._busy()
        said = [message for message in s.socket.sent if message["type"] in ("hearing", "thinking")]
        assert said[-1] == {"type": "thinking", "on": True}
        thinking.set()
        await s._reply

    asyncio.run(example())


@pytest.mark.parametrize("first, second, result, tries", [
    ("Mother.", "Maths.", "Maths.", 2), ("Mother.", "Science, maths or social science.", "Mother.", 2),
    ("", "Science.", "", 1), ("Hello.", "Science.", "Hello.", 1), ("In science.", "Maths.", "In science.", 1), ("I do not know yet", "Maths.", "I do not know yet", 1)])
def test_a_misheard_subject_is_listened_to_again(first, second, result, tries):
    class Ears:
        heard = []

        def write_down(self, audio, topic):
            self.heard.append(topic)
            return second if topic else first

    async def example():
        s = make()
        s.tutor.mode, s.transcriber = "subject", Ears()
        s.transcriber.heard = []
        assert await s._write_down(np.zeros(16)) == result
        assert len(s.transcriber.heard) == tries

    asyncio.run(example())


@pytest.mark.parametrize("said, asked", [("Stop.", []), ("No, stop. Go to dashboard.", ["go to dashboard"])])
def test_stop_silences_the_tutor(said, asked):
    async def example():
        s = make()
        s._begin(s._plain("Think of a chair, the water in your bottle, and the air."))
        await s._reply
        await send(s, "playing", id=s._next_id)
        assert s._sounding
        s.socket.sent.clear()
        await speak(s, said)
        kinds = [message["type"] for message in s.socket.sent]
        assert "stop" in kinds and s.tutor.heard == asked
        if not asked:
            assert "stopped" in kinds and "line" not in kinds and not s._sounding

    asyncio.run(example())


def test_stop_works_before_the_learner_has_finished_the_turn():
    async def example():
        s = make()
        s._begin(s._plain("Think of a chair."))
        await s._reply
        await send(s, "playing", id=s._next_id)

        async def transcribe(audio):
            return "Stop."
        s._write_down = transcribe
        await s._audio(np.full(4096, 12000, "<i2").tobytes() + bytes(20000))  # only 0.6 seconds of quiet so far
        await s._early
        assert not s._sounding and s._turn is None

    asyncio.run(example())


def test_go_on_after_stop_repeats_what_was_cut_off():
    async def example():
        s = make()
        s._begin(s._plain("Think of a chair."))
        await s._reply
        await send(s, "playing", id=s._next_id)
        await speak(s, "Stop.")
        await speak(s, "Go on.")
        assert s.tutor.heard == ["repeat"]

    asyncio.run(example())


def test_a_test_recording_holds_the_turn_but_not_private_words(tmp_path):
    from server.diary import Diary

    async def example():
        s = make()
        s.socket = Diary(s.socket, True, tmp_path)
        s.note = s.socket.note
        await speak(s, "option A")
        s.socket.write()
        text = (s.socket.folder / "conversation.jsonl").read_text("utf8")
        assert '"option A"' in text and '"said"' in text and "wait" in text
        assert (s.socket.folder / "001.wav").stat().st_size > 1000
        s.socket.heard_sound(bytes(6000))
        s.note("words", text="a secret")
        await s.socket.send_text(json.dumps({"type": "view", "in_confidence": True}))
        s.socket.write()
        text = (s.socket.folder / "conversation.jsonl").read_text("utf8")
        assert "a secret" not in text and "not recorded" in text and not (s.socket.folder / "002.wav").exists()

    asyncio.run(example())


def test_nothing_is_recorded_unless_it_was_asked_for(monkeypatch):
    from server import diary
    monkeypatch.delenv("V2L_RECORD", raising=False)
    assert diary.wanted() == ""
