"""Compare the app's loudness detector with Silero VAD on synthetic speech.

    backend/.venv/Scripts/python.exe frontend/e2e/benchmark/vad_compare.py <speech folder>

Silero is the copy that faster-whisper already installs, so nothing is downloaded.
Question asked: with noise in the room, does the detector notice that the learner
stopped (950 ms of quiet), and does it stay off when nobody speaks?
The noise is generated and the voices are synthetic. This says nothing about a real
classroom, a real microphone or children's voices.
"""

import sys
import wave
from pathlib import Path

import numpy as np
from faster_whisper.vad import VadOptions, get_speech_timestamps

RATE = 16000
FRAME = RATE // 60  # the browser checks once per animation frame
WINDOW = 512  # AnalyserNode.fftSize
CLIPS = ["bench-complete-letter", "bench-complete-sentence", "bench-negated", "submit", "next", "yes"]
rng = np.random.default_rng(7)


def read(path: Path) -> np.ndarray:
    with wave.open(str(path)) as file:
        return np.frombuffer(file.readframes(file.getnframes()), np.int16).astype(np.float32) / 32768


def rms(x: np.ndarray) -> float:
    return float(np.sqrt(np.mean(x**2)))


def trimmed(x: np.ndarray) -> np.ndarray:
    loud = np.flatnonzero(np.abs(x) > 0.01)
    x = x[loud[0] : loud[-1] + 1]
    return x * (0.05 / rms(x))


def fan(size: int) -> np.ndarray:
    """Low-pass noise with a blade tone."""
    spectrum = np.fft.rfft(rng.standard_normal(size))
    spectrum /= 1 + (np.fft.rfftfreq(size, 1 / RATE) / 300) ** 1.5
    noise = np.fft.irfft(spectrum, size)
    noise += 0.3 * rms(noise) * np.sin(2 * np.pi * 95 * np.arange(size) / RATE)
    return (noise / rms(noise)).astype(np.float32)


def babble(size: int, voices: list[np.ndarray]) -> np.ndarray:
    total = np.zeros(size, np.float32)
    for voice in voices:
        total += np.roll(np.resize(voice, size), int(rng.integers(size)))
    return total / rms(total)


def loudness_speech(x: np.ndarray) -> np.ndarray:
    """The rule in useVoice.ts: 200 ms of room sound sets the threshold."""
    levels = np.array([rms(x[max(0, i - WINDOW) : i]) for i in range(FRAME, len(x), FRAME)])
    threshold = min(0.016, max(0.008, levels[:12].mean() * 1.3))
    return levels >= threshold


def silero_speech(x: np.ndarray) -> np.ndarray:
    active = np.zeros(len(range(FRAME, len(x), FRAME)), bool)
    options = VadOptions(min_silence_duration_ms=100, speech_pad_ms=0)
    for part in get_speech_timestamps(x, options):
        active[part["start"] // FRAME : part["end"] // FRAME + 1] = True
    return active


def notices_end(active: np.ndarray, end_frame: int) -> bool:
    """True when 950 ms of quiet starts within 300 ms of the real end, and speech was heard."""
    if active[:end_frame].sum() < 11:
        return False
    tail = active[max(0, end_frame - 18) : end_frame + 18 + 57]
    return any(not tail[i : i + 57].any() for i in range(0, len(tail) - 56))


def main() -> None:
    folder = Path(sys.argv[1])
    speech = [trimmed(read(folder / f"{voice}-{clip}.wav")) for voice in ("David", "Zira") for clip in CLIPS]
    chatter = [trimmed(read(folder / f"{v}-bench-bystander-after-other.wav")) for v in ("David", "Zira")] + speech
    lead, tail = RATE, 2 * RATE
    print(f"{'room':<20}{'end noticed: loudness':>24}{'Silero':>10}{'false speech: loudness':>26}{'Silero':>10}")
    for name, snr in [("quiet", None), ("fan", 20), ("fan", 10), ("fan", 5), ("fan", 0), ("chatter", 20), ("chatter", 10), ("chatter", 0)]:
        ends, falses = {"loudness": 0, "silero": 0}, {"loudness": 0, "silero": 0}
        for clip in speech:
            size = lead + len(clip) + tail
            if snr is None:
                noise = rng.standard_normal(size).astype(np.float32) * 0.0005
            else:
                source = fan(size) if name == "fan" else babble(size, chatter)
                noise = source * 0.05 / 10 ** (snr / 20)
            mixed = noise.copy()
            mixed[lead : lead + len(clip)] += clip
            for label, detect in (("loudness", loudness_speech), ("silero", silero_speech)):
                ends[label] += notices_end(detect(mixed), (lead + len(clip)) // FRAME)
                falses[label] += bool(detect(noise).mean() > 0.1)
        room = name if snr is None else f"{name} {snr} dB SNR"
        n = len(speech)
        print(f"{room:<20}{ends['loudness']:>21}/{n}{ends['silero']:>7}/{n}{falses['loudness']:>23}/{n}{falses['silero']:>7}/{n}")


if __name__ == "__main__":
    main()
