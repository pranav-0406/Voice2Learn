"""Speaks: turns a sentence into audio with the Kokoro voice, on this computer."""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import os
import re

import numpy as np

FOLDER = Path(__file__).parents[1] / "models"


class VoiceUnavailable(Exception):
    """The voice files are missing or could not be loaded."""


def readable(text: str) -> str:
    """Spells out what the voice would otherwise stumble over."""
    text = re.sub(r"(\d),(?=\d)", r"\1", text)
    for symbol, word in (("°", " degrees"), ("×", " times "), ("÷", " divided by "), ("=", " equals "), ("%", " percent"), ("₹", " rupees ")):
        text = text.replace(symbol, word)
    return " ".join(text.split())


class Voice:
    def __init__(self) -> None:
        self._kokoro = None
        # One worker, so that sentences are made in order and unstarted ones can be cancelled.
        self._worker = ThreadPoolExecutor(1, "voice")
        self._kept: OrderedDict[tuple, tuple[np.ndarray, int]] = OrderedDict()

    @staticmethod
    def installed() -> bool:
        return all((FOLDER / name).is_file() for name in ("kokoro-v1.0.onnx", "voices-v1.0.bin"))

    def load(self) -> None:
        if self._kokoro is None:
            if not self.installed():
                raise VoiceUnavailable("The voice files are not in the models folder.")
            import onnxruntime
            from kokoro_onnx import Kokoro

            options = onnxruntime.SessionOptions()
            options.intra_op_num_threads = min(8, os.cpu_count() or 4)
            session = onnxruntime.InferenceSession(str(FOLDER / "kokoro-v1.0.onnx"), options, providers=["CPUExecutionProvider"])
            self._kokoro = Kokoro.from_session(session, str(FOLDER / "voices-v1.0.bin"))

    def prepare(self, text: str, voice: str = "af_heart", speed: float = 0.95) -> asyncio.Future:
        return asyncio.get_running_loop().run_in_executor(self._worker, self.say, text, voice, speed)

    def say(self, text: str, voice: str = "af_heart", speed: float = 0.95) -> tuple[np.ndarray, int]:
        """16-bit samples and their rate. Recent sentences are kept, because lessons repeat."""
        key = (text, voice, speed)
        if key in self._kept:
            self._kept.move_to_end(key)
            return self._kept[key]
        self.load()
        samples, rate = self._kokoro.create(readable(text), voice=voice, speed=speed, lang="en-gb" if voice.startswith("b") else "en-us")
        result = (np.clip(samples * 32767, -32768, 32767).astype("<i2"), rate)
        self._kept[key] = result
        if len(self._kept) > 300:
            self._kept.popitem(last=False)
        return result
