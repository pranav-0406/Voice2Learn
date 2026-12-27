"""Measures how often v2 hears a quiz answer as a different choice, and what warns it.

Computer voices say quiz answers. The sound is then spoiled in ways that happen in a classroom,
and goes through the app's own speech recognition and choice matching. The answer that was meant
is known, so each result can be marked. These are computer voices, not children.

Run the two steps one after the other, so that the voice and Whisper never share the memory:
  python tests/hearing_check.py say FOLDER          makes the recordings (synthetic, not for git)
  python tests/hearing_check.py hear FOLDER OUT.csv  writes one row for each recording
"""
import csv, json, random, sys, time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parents[1]))
from server.lessons import load

RATE = 16000
SEED = 20261227
# The h voices are Kokoro's Hindi voices reading English.
VOICES = ("af_heart", "am_michael", "bf_emma", "bm_george", "hf_alpha", "hf_beta", "hm_omega", "hm_psi")
SPOILERS = ("clean", "noise", "loud noise", "quiet", "muffled", "start lost", "end lost", "slow and muffled")


def phrase(style: str, option: int, choice: str) -> str:
    words = choice[0].lower() + choice[1:]
    return {"letter": f"{'ABC'[option]}.", "option": f"Option {'ABC'[option]}.", "place": f"The {('first', 'second', 'third')[option]} one.",
            "words": f"{choice}.", "um": f"Um, {words}."}[style]


def plan() -> list[dict]:
    """Three answers for each question, one for each choice, each spoiled in three ways."""
    pick, rows = random.Random(SEED), []
    for lesson in load().values():
        for question in lesson["quiz"]:
            for option, choice in enumerate(question["choices"]):
                style = pick.choice(("letter", "option", "place", "words", "words", "um"))
                rows.append({"id": f"{question['id']}-{option}", "question": question["id"], "choices": question["choices"], "correct": question["correct"],
                             "meant": option, "style": style, "text": phrase(style, option, choice), "voice": pick.choice(VOICES),
                             "speed": pick.choice((0.7, 0.85, 1.0, 1.15)), "spoilers": ["clean", *pick.sample(SPOILERS[1:], 2)]})
    return rows


def spoil(audio: np.ndarray, how: str, noise: np.random.Generator) -> np.ndarray:
    audio = audio / max(1e-6, np.abs(audio).max()) * 0.5
    power = np.sqrt(np.mean(audio**2))

    def hiss(size: int) -> np.ndarray:
        """Noise with more low than high sound, as in a room with a fan and people."""
        shape = np.fft.rfft(noise.standard_normal(size))
        shape /= np.sqrt(np.maximum(1, np.arange(len(shape)) * RATE / size / 100))
        made = np.fft.irfft(shape, size)
        return made / np.sqrt(np.mean(made**2))

    def muffle(sound: np.ndarray) -> np.ndarray:
        """Consonants lose their edges: high sound is removed and each moment smears into the next."""
        spectrum, pitch = np.fft.rfft(sound), np.fft.rfftfreq(len(sound), 1 / RATE)
        low = np.fft.irfft(spectrum / (1 + (pitch / 1300) ** 4), len(sound))
        smear = np.exp(-np.arange(int(0.12 * RATE)) / (0.03 * RATE))
        return np.convolve(low, smear / smear.sum())[: len(sound)]

    voiced = np.flatnonzero(np.abs(audio) > 0.02)
    first, last = (voiced[0], voiced[-1]) if len(voiced) else (0, len(audio))
    if how == "noise":
        audio = audio + hiss(len(audio)) * power * 10 ** (-8 / 20)
    elif how == "loud noise":
        audio = audio + hiss(len(audio)) * power * 10 ** (2 / 20)
    elif how == "quiet":
        audio = audio * 0.03 + hiss(len(audio)) * 0.002
    elif how == "muffled":
        audio = muffle(audio) + hiss(len(audio)) * power * 0.05
    elif how == "start lost":
        audio = audio[first + int(0.3 * (last - first)):]
    elif how == "end lost":
        audio = audio[: first + int(0.6 * (last - first))]
    elif how == "slow and muffled":
        # Played slower, which also lowers the pitch.
        slow = np.interp(np.arange(0, len(audio), 0.7), np.arange(len(audio)), audio)
        audio = muffle(slow) + hiss(len(slow)) * power * 0.1
    pad = np.zeros(int(0.4 * RATE))
    return np.clip(np.concatenate([pad, audio, pad]), -1, 1).astype(np.float32)


def say(folder: Path) -> None:
    from server.voice import Voice

    folder.mkdir(parents=True, exist_ok=True)
    voice, started, rows = Voice(), time.time(), plan()
    for n, row in enumerate(rows):
        path = folder / f"{row['id'].replace('/', '_')}.npy"
        if not path.exists():
            samples, rate = voice.say(row["text"], row["voice"], row["speed"])
            sound = samples.astype(np.float32) / 32768
            np.save(path, np.interp(np.arange(0, len(sound), rate / RATE), np.arange(len(sound)), sound).astype(np.float32))
        if n % 50 == 0:
            print(f"{n}/{len(rows)} {time.time() - started:.0f}s", flush=True)


def hear(folder: Path, out: Path) -> None:
    from server.ears import Transcriber
    from server.mind import said_plainly

    ears, noise, started = Transcriber(), np.random.default_rng(SEED), time.time()
    with out.open("w", newline="", encoding="utf-8") as file:
        table = None
        for n, row in enumerate(plan()):
            audio = np.load(folder / f"{row['id'].replace('/', '_')}.npy")
            topic = "A, B, C. " + ". ".join(row["choices"]) + "."  # the same hint as Session._topic
            for how in row["spoilers"]:
                heard = ears.write_down(spoil(audio, how, noise), topic)
                option = said_plainly(heard.text, row["choices"])
                result = {"question": row["question"], "voice": row["voice"], "speed": row["speed"], "style": row["style"], "spoiled": how, "said": row["text"],
                          "heard": heard.text, "clearness": "" if heard.clearness is None else round(heard.clearness, 4), "meant": row["meant"],
                          "option": "" if option is None else option, "correct": row["correct"], "choices": json.dumps(row["choices"], ensure_ascii=False)}
                table = table or csv.DictWriter(file, list(result))
                if n == 0 and how == "clean":
                    table.writeheader()
                table.writerow(result)
            file.flush()
            if n % 25 == 0:
                print(f"{n} {time.time() - started:.0f}s", flush=True)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "say":
        say(Path(sys.argv[2]))
    elif len(sys.argv) == 4 and sys.argv[1] == "hear":
        hear(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        sys.exit(__doc__)
