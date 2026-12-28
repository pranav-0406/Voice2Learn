"""Does telling the recogniser the four subjects help one-word answers, and does it invent subjects from noise?

Uses the tutor's own generated voices, so it shows nothing about real learners. Each part takes under a minute.
Usage: python tests/subject_hint_check.py speech|noise ["the app"]
"""
import asyncio, sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parents[1]))
from server.ears import RATE, Transcriber
from server.tutor import SUBJECT_WORDS, words
from server.voice import Voice
import re

HINTS = {"no hint": "", "hint": "Science, maths, English or social science.", "the app: hint only on a second try": None}
WANTED = {"Science": "science", "Maths": "math", "English": "english", "Social science": "social science"}


async def listen(ears, audio, hint):
    if hint is not None:
        return ears.write_down(audio, hint)
    from types import SimpleNamespace
    from server.session import Session
    app = Session.__new__(Session)
    app.transcriber, app.tutor = ears, SimpleNamespace(mode="subject", confirming=False)
    return await app._write_down(audio)


async def main():
    voice, ears = Voice(), Transcriber()
    ears.load()
    clips = []
    part = sys.argv[1] if len(sys.argv) > 1 else "speech"
    for speaker in () if part == "noise" else ("af_heart", "am_michael", "bf_emma", "bm_george"):
        for speed in (0.8, 1.1):
            for phrase in WANTED:
                samples, rate = await voice.prepare(phrase + ".", speaker, speed)
                audio = np.interp(np.arange(0, len(samples), rate / RATE), np.arange(len(samples)), samples) / 32768
                clips.append((f"{speaker} {speed}", phrase, np.pad(audio, 3000).astype(np.float32)))
    rng, noise = np.random.default_rng(1), []
    for loud in () if part == "speech" else (0.003, 0.02, 0.1):
        hiss = rng.normal(0, loud, RATE)
        hum = loud * np.sin(2 * np.pi * 120 * np.arange(RATE) / RATE)
        breath = np.convolve(rng.normal(0, loud * 4, RATE), np.ones(12) / 12, "same") * np.hanning(RATE)
        knock = np.pad(rng.normal(0, loud * 5, 900) * np.exp(-np.arange(900) / 200), (6000, RATE - 6900))
        noise += [("hiss", hiss), ("hum", hum), ("breath", breath), ("knock", knock)]
    only = sys.argv[2:]
    for name, hint in HINTS.items():
        if only and name.split(":")[0] not in " ".join(only):
            continue
        wrong = [(who, phrase, heard) for who, phrase, audio in clips
                 if WANTED[phrase] not in (heard := await listen(ears, audio, hint)).lower() or (phrase == "Science" and "social" in heard.lower())]
        invented = [(kind, heard) for kind, audio in noise
                    if re.search(rf"\b(?:{SUBJECT_WORDS})\b", " ".join(words(heard := await listen(ears, audio.astype(np.float32), hint))))]
        print(f"{name}: {len(clips) - len(wrong)} of {len(clips)} right; a subject invented from {len(invented)} of {len(noise)} noises", flush=True)
        for miss in wrong + invented:
            print("  ", *miss, sep=" | ")

asyncio.run(main())
