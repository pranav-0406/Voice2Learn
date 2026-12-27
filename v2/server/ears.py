"""Listens: finds where speech starts and ends, then writes down what was said.

Everything runs on this computer. Audio is held in memory only while a sentence is being
spoken and transcribed. It is never written to disk.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import os
from pathlib import Path
import re

import numpy as np

RATE = 16000
WINDOW = 512  # 32 ms, the size the speech detector works with
MODEL = os.environ.get("V2L_WHISPER", "small")


@dataclass(frozen=True)
class Heard:
    kind: str  # started, paused, resumed, finished, dropped
    audio: np.ndarray | None = None
    longest_pause: float = 0.0  # seconds of silence inside the turn


@dataclass(frozen=True)
class Said:
    text: str
    clearness: float | None = None  # Whisper's average log probability for its least certain part. 0 is certain.


class Listener:
    """Turns a stream of samples into spoken turns.

    `pause` is the silence that ends a turn. It is long because many learners stop in the
    middle of a sentence. `speculate` is the shorter silence after which the text can already
    be prepared, so that a long pause does not also mean a slow answer.
    """

    def __init__(self, detect, pause: float = 1.3, speculate: float = 0.5, longest: float = 40.0) -> None:
        self._detect = detect
        self.pause, self.speculate, self.longest = pause, speculate, longest
        self.guarded = False  # set while the tutor is talking, when more evidence is needed
        self.reset()

    def reset(self) -> None:
        self._left = np.zeros(0, np.float32)
        self._before: deque[np.ndarray] = deque(maxlen=14)  # about 450 ms kept from before speech was certain
        self._turn: list[np.ndarray] = []
        self._loud = self._quiet = self._voiced = 0
        self._told_pause = False
        self._gap = 0  # the longest silence inside this turn, in windows
        self._idle = 0
        self._detect.reset()

    @property
    def talking(self) -> bool:
        return bool(self._turn)

    def feed(self, samples: np.ndarray) -> list[Heard]:
        events: list[Heard] = []
        self._left = np.concatenate([self._left, samples])
        while len(self._left) >= WINDOW:
            window, self._left = self._left[:WINDOW], self._left[WINDOW:]
            events += self._step(window, self._detect(window))
        return events

    def _step(self, window: np.ndarray, chance: float) -> list[Heard]:
        if not self._turn:
            self._before.append(window)
            # The detector slowly goes deaf in a long silence: after 20 seconds it missed a clear
            # "hello". Starting it afresh every two quiet seconds keeps it sharp.
            self._idle = self._idle + 1 if chance < 0.15 else 0
            if self._idle >= 62:
                self._idle = 0
                self._detect.reset()
            self._loud = self._loud + 1 if chance > (0.7 if self.guarded else 0.5) else max(0, self._loud - 1)
            if self._loud < (6 if self.guarded else 4):
                return []
            self._turn, self._voiced, self._quiet, self._told_pause = list(self._before), self._loud, 0, False
            self._before.clear()
            self._loud = self._gap = 0
            return [Heard("started")]
        self._turn.append(window)
        events = []
        if chance > 0.35:
            self._voiced += 1
            self._gap, self._quiet = max(self._gap, self._quiet), 0
            if self._told_pause:
                self._told_pause = False
                events.append(Heard("resumed"))
        else:
            self._quiet += 1
        silence = self._quiet * WINDOW / RATE
        too_long = len(self._turn) * WINDOW / RATE >= self.longest
        if silence >= self.pause or too_long:
            audio, voiced = np.concatenate(self._turn), self._voiced
            self._turn = []
            events.append(Heard("finished", audio, self._gap * WINDOW / RATE) if voiced >= 4 else Heard("dropped"))
        elif silence >= self.speculate and not self._told_pause:
            self._told_pause = True
            events.append(Heard("paused", np.concatenate(self._turn)))
        return events


class SpeechDetector:
    """The Silero voice detector that comes with faster-whisper, run one window at a time."""

    def __init__(self) -> None:
        import faster_whisper
        import onnxruntime

        options = onnxruntime.SessionOptions()
        options.inter_op_num_threads = options.intra_op_num_threads = 1
        options.log_severity_level = 4
        path = Path(faster_whisper.__file__).parent / "assets" / "silero_vad_v6.onnx"
        self._session = onnxruntime.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])
        self.reset()

    def reset(self) -> None:
        self._h = self._c = np.zeros((1, 1, 128), np.float32)
        self._context = np.zeros(64, np.float32)

    def __call__(self, window: np.ndarray) -> float:
        audio = np.concatenate([self._context, window])[None].astype(np.float32)
        chance, self._h, self._c = self._session.run(None, {"input": audio, "h": self._h, "c": self._c})
        self._context = window[-64:]
        return float(chance.reshape(-1)[0])


# What Whisper tends to write for breaths and hum.
INVENTED = {"thank you", "thanks for watching", "thank you for watching", "you", "bye bye", "subtitles by the amaraorg community", "please subscribe"}


class Transcriber:
    def __init__(self) -> None:
        self._model = None

    def load(self) -> None:
        if self._model is None:
            from faster_whisper import WhisperModel

            self._model = WhisperModel(MODEL, device="cpu", compute_type="int8", cpu_threads=min(8, os.cpu_count() or 4), local_files_only=True)

    def write_down(self, audio: np.ndarray, topic: str = "") -> Said:
        """The words that were said, or nothing when it was not clear speech."""
        self.load()
        segments, _ = self._model.transcribe(audio, language="en", beam_size=2, initial_prompt=topic or None,
                                             condition_on_previous_text=False, without_timestamps=True, vad_filter=False)
        kept, clearness = [], []
        for segment in segments:
            plain = re.sub(r"[^a-z ]", "", segment.text.lower()).strip()
            doubtful = segment.no_speech_prob > 0.6 and segment.avg_logprob < -0.7
            if not doubtful and segment.avg_logprob > -1.6 and not (plain in INVENTED and segment.no_speech_prob > 0.25):
                kept.append(segment.text.strip())
                clearness.append(segment.avg_logprob)
        text = " ".join(kept).strip()
        # With nothing to hear, Whisper can copy the hint it was given.
        letters = lambda value: re.sub(r"[^a-z]", "", value.lower())
        if not text or len(text.split()) >= 3 and topic and letters(topic).startswith(letters(text)):
            return Said("")
        return Said(text, min(clearness))
