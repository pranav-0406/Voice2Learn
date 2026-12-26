"""Checks that this computer can run Voice2Learn without the internet. Run it before a demo.

    python -m app.tools.check_demo

It opens no microphone, does not touch the learner database, and downloads nothing: while it
runs, any connection to another computer is refused and counted as a problem.
"""

import math
import os
import socket
import struct
import sys
import tempfile
import time
import wave
from collections.abc import Callable
from pathlib import Path

from app.core.config import LOCAL_HOSTS, Settings, get_settings
from app.db.database import Database, initialize_database
from app.stt.provider import FasterWhisperProvider

PORT = 8000
_CLOUD_LEFTOVERS = ("GROQ_API_KEY", "VOICE2LEARN_GROQ_API_KEY")


class Problem(Exception):
    """What is wrong, and what to do about it."""


def refuse_the_internet() -> list[str]:
    """Returns a list that fills with every host this process tries to reach."""
    attempts: list[str] = []
    connect, look_up = socket.socket.connect, socket.getaddrinfo

    def allowed(host: object) -> bool:
        return host is None or str(host) in LOCAL_HOSTS

    def guarded_connect(self, address):
        if isinstance(address, tuple) and not allowed(address[0]):
            attempts.append(str(address[0]))
            raise OSError("The demo check allows no internet connection")
        return connect(self, address)

    def guarded_look_up(host, *args, **kwargs):
        if not allowed(host):
            attempts.append(str(host))
            raise socket.gaierror("The demo check allows no internet connection")
        return look_up(host, *args, **kwargs)

    socket.socket.connect = guarded_connect
    socket.getaddrinfo = guarded_look_up
    return attempts


def check_cloud(settings: Settings) -> str:
    if settings.cloud_ai:
        raise Problem("VOICE2LEARN_CLOUD_AI is on, so speech can leave this computer. Remove it from backend/.env.")
    if any((os.getenv(name) or "").strip() for name in _CLOUD_LEFTOVERS):
        return "off. A cloud key is still configured and is not used"
    return "off"


def check_speech(settings: Settings) -> str:
    provider = FasterWhisperProvider(settings)
    started = time.perf_counter()
    try:
        provider.prepare()
    except Exception as error:
        raise Problem(
            "The speech model is not on this computer. docs/OFFLINE_READINESS.md has the one-time download command."
        ) from error
    loaded = time.perf_counter()
    with tempfile.TemporaryDirectory() as folder:
        sound = Path(folder) / "tone.wav"
        with wave.open(str(sound), "wb") as file:
            file.setparams((1, 2, 16_000, 0, "NONE", ""))
            file.writeframes(b"".join(struct.pack("<h", int(3000 * math.sin(i / 6))) for i in range(16_000)))
        provider.transcribe(sound)
    done = time.perf_counter()
    return f"model '{settings.stt_model_size}' loaded in {loaded - started:.1f} s, one second of sound took {done - loaded:.1f} s"


def check_lessons() -> str:
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "check.sqlite3"
        initialize_database(path)
        if not Database(path).has_lessons():
            raise Problem("The lessons are missing from this copy of the project.")
    return "ready"


def check_pages(settings: Settings) -> str:
    page = (settings.web_folder or Path()) / "index.html"
    if settings.web_folder is None or not page.is_file():
        raise Problem("The pages are not built. Run 'npm run build' in the frontend folder.")
    source = settings.web_folder.parent / "src"
    newest = max((file.stat().st_mtime for file in source.rglob("*") if file.is_file()), default=0)
    if newest > page.stat().st_mtime:
        raise Problem("The pages are older than the source code. Run 'npm run build' in the frontend folder.")
    return "built"


def check_port() -> str:
    with socket.socket() as probe:
        probe.settimeout(1)
        if probe.connect_ex(("127.0.0.1", PORT)) == 0:
            raise Problem(f"Another program uses port {PORT}. Close it, or a Voice2Learn server that is still running.")
    return f"{PORT} is free"


def main() -> int:
    attempts = refuse_the_internet()
    settings = get_settings()
    checks: list[tuple[str, Callable[[], str]]] = [
        ("Cloud services", lambda: check_cloud(settings)),
        ("Speech recognition", lambda: check_speech(settings)),
        ("Lessons", check_lessons),
        ("Pages", lambda: check_pages(settings)),
        ("Port", check_port),
    ]
    problems = 0
    for name, check in checks:
        try:
            print(f"OK       {name}: {check()}")
        except Problem as problem:
            problems += 1
            print(f"PROBLEM  {name}: {problem}")
    if attempts:
        problems += 1
        print(f"PROBLEM  Internet: something tried to reach {', '.join(sorted(set(attempts)))}")
    else:
        print("OK       Internet: nothing tried to use it")
    print("\nStill to check by hand: the microphone, the speakers, and an English voice in Windows.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
