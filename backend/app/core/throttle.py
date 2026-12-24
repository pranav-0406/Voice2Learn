"""Slows down repeated wrong PINs. A 4-digit PIN has only 10,000 values."""

from __future__ import annotations

import math
import threading
import time
from collections.abc import Callable

FREE_ATTEMPTS = 5
FIRST_WAIT_SECONDS = 30
LONGEST_WAIT_SECONDS = 15 * 60


class SignInThrottle:
    """Counts failures per nickname in memory, so a server restart clears them.

    The first few mistakes cost nothing, because mistyping is likely for the
    learners this app is for. Waits then double up to a limit.
    """

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._failures: dict[str, tuple[int, float]] = {}

    def seconds_to_wait(self, nickname: str) -> int:
        with self._lock:
            _, blocked_until = self._failures.get(self._key(nickname), (0, 0.0))
            return max(0, math.ceil(blocked_until - self._clock()))

    def record_failure(self, nickname: str) -> None:
        with self._lock:
            now = self._clock()
            self._forget_old(now)
            key = self._key(nickname)
            count = self._failures.get(key, (0, 0.0))[0] + 1
            wait = 0.0
            if count >= FREE_ATTEMPTS:
                wait = min(LONGEST_WAIT_SECONDS, FIRST_WAIT_SECONDS * 2 ** min(count - FREE_ATTEMPTS, 10))
            self._failures[key] = (count, now + wait)

    def record_success(self, nickname: str) -> None:
        with self._lock:
            self._failures.pop(self._key(nickname), None)

    def reset(self) -> None:
        with self._lock:
            self._failures.clear()

    def _forget_old(self, now: float) -> None:
        for key, (_, until) in list(self._failures.items()):
            if now - until > LONGEST_WAIT_SECONDS:
                del self._failures[key]

    @staticmethod
    def _key(nickname: str) -> str:
        return nickname.strip().casefold()


sign_in_throttle = SignInThrottle()
