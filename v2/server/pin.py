"""An optional PIN for the pages that adults use: progress and the lesson maker.

Learners do not need one. A PIN said aloud is not a secret, and some learners cannot type.
Forgotten it? Close the app, then run: python -m server.pin
"""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import time

STAYS_OPEN = 30 * 60  # seconds without use
FREE_TRIES, LONGEST_WAIT = 5, 15 * 60


class TooManyTries(Exception):
    def __init__(self, wait: float) -> None:
        self.wait = max(1, round(wait))


def _hash(pin: str, salt: bytes) -> str:
    return hashlib.scrypt(pin.encode(), salt=salt, n=2**14, r=8, p=1).hex()


class Door:
    def __init__(self, store, clock=time.time) -> None:
        self.store, self.clock = store, clock
        self._keys: dict[str, float] = {}

    @property
    def has_pin(self) -> bool:
        return self.store.kept("pin") is not None

    def is_open(self, key: str | None) -> bool:
        if not self.has_pin:
            return True
        now = self.clock()
        self._keys = {known: until for known, until in self._keys.items() if until > now}
        if key not in self._keys:
            return False
        self._keys[key] = now + STAYS_OPEN
        return True

    def _new_key(self) -> str:
        key = secrets.token_urlsafe(32)
        self._keys[key] = self.clock() + STAYS_OPEN
        return key

    def choose(self, pin: str) -> str:
        if not re.fullmatch(r"\d{4,8}", pin):
            raise ValueError("Use 4 to 8 digits.")
        salt = os.urandom(16)
        self.store.keep("pin", {"salt": salt.hex(), "hash": _hash(pin, salt)})
        self.store.keep("pin_tries", None)
        self._keys.clear()
        return self._new_key()

    def remove(self) -> None:
        self.store.keep("pin", None)
        self.store.keep("pin_tries", None)

    def unlock(self, pin: str) -> str | None:
        """A key for this browser, or None for a wrong PIN. The waits survive a restart of the app."""
        tries = self.store.kept("pin_tries") or {"wrong": 0, "until": 0}
        if (wait := tries["until"] - self.clock()) > 0:
            raise TooManyTries(min(wait, LONGEST_WAIT))
        saved = self.store.kept("pin")
        if saved and hmac.compare_digest(_hash(pin, bytes.fromhex(saved["salt"])), saved["hash"]):
            self.store.keep("pin_tries", None)
            return self._new_key()
        wrong = tries["wrong"] + 1
        pause = min(LONGEST_WAIT, 30 * 2 ** (wrong - FREE_TRIES)) if wrong >= FREE_TRIES else 0
        self.store.keep("pin_tries", {"wrong": wrong, "until": self.clock() + pause})
        return None


if __name__ == "__main__":
    from pathlib import Path

    from .learner import Store

    Door(Store(os.environ.get("V2L_DATABASE") or Path(__file__).parents[1] / "data" / "learners.db")).remove()
    print("The PIN is gone. Start the app and choose a new one on the Progress page.")
