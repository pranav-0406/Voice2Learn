"""Logins for parents and teachers, on this one computer.

A child has no password. A password said aloud is not a secret, and some children cannot type.
  parent   sees the progress of their own children
  teacher  sees the progress of their class, and can use the lesson maker
  in charge  one of the two, the first to make a login. Adds the others and chooses whom they see.
Until somebody makes a login, the adult pages are open to everyone who uses the computer.

PIN forgotten? Close the app, then run: python -m server.logins
"""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import time

ROLES = ("parent", "teacher")
STAYS_OPEN = 30 * 60  # seconds without use
FREE_TRIES, LONGEST_WAIT = 5, 15 * 60


class TooManyTries(Exception):
    def __init__(self, wait: float) -> None:
        self.wait = max(1, round(wait))


def _hash(pin: str, salt: bytes) -> str:
    return hashlib.scrypt(pin.encode(), salt=salt, n=2**14, r=8, p=1).hex()


def _sealed(pin: str) -> tuple[str, str]:
    if not re.fullmatch(r"[0-9]{4,8}", pin):
        raise ValueError("Use 4 to 8 digits for the PIN.")
    salt = os.urandom(16)
    return salt.hex(), _hash(pin, salt)


class Logins:
    def __init__(self, store, clock=time.time) -> None:
        self.store, self.clock = store, clock
        self._keys: dict[str, tuple[int, float]] = {}
        store.script("""
            CREATE TABLE IF NOT EXISTS login (
                id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE COLLATE NOCASE, role TEXT NOT NULL, in_charge INTEGER NOT NULL DEFAULT 0,
                salt TEXT NOT NULL, hash TEXT NOT NULL, wrong INTEGER NOT NULL DEFAULT 0, until REAL NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS sees (
                login_id INTEGER NOT NULL REFERENCES login(id) ON DELETE CASCADE,
                learner_id INTEGER NOT NULL REFERENCES learner(id) ON DELETE CASCADE, PRIMARY KEY (login_id, learner_id));
        """)
        # The single PIN that this app had for a short time becomes the first login.
        if (old := store.kept("pin")) and not self.any():
            store.run("INSERT INTO login (name, role, in_charge, salt, hash) VALUES ('Adult', 'teacher', 1, ?, ?)", (old["salt"], old["hash"]))
        store.keep("pin", None)

    def any(self) -> bool:
        return bool(self.store.run("SELECT 1 FROM login LIMIT 1"))

    def names(self) -> list[str]:
        return [row[0] for row in self.store.run("SELECT name FROM login ORDER BY name")]

    def person(self, login_id: int) -> dict | None:
        row = self.store.run("SELECT id, name, role, in_charge FROM login WHERE id = ?", (login_id,))
        return dict(zip(("id", "name", "role", "in_charge"), row[0])) | {"in_charge": bool(row[0][3])} if row else None

    def everyone(self) -> list[dict]:
        ids = [row[0] for row in self.store.run("SELECT id FROM login ORDER BY in_charge DESC, name")]
        return [self.person(login_id) | {"learners": sorted(self._linked(login_id))} for login_id in ids]

    def _linked(self, login_id: int) -> set[int]:
        return {row[0] for row in self.store.run("SELECT learner_id FROM sees WHERE login_id = ?", (login_id,))}

    # ---- who may do what. `me` is None when nobody is signed in. ----

    def may_see(self, me: dict | None, learner_id: int) -> bool:
        if not self.any():
            return True
        return bool(me) and (me["in_charge"] or learner_id in self._linked(me["id"]))

    def may_delete(self, me: dict | None, learner_id: int) -> bool:
        return self.may_see(me, learner_id) and (me is None or me["in_charge"] or me["role"] == "parent")

    def may_make_lessons(self, me: dict | None) -> bool:
        return not self.any() or bool(me) and (me["in_charge"] or me["role"] == "teacher")

    def may_manage(self, me: dict | None) -> bool:
        return not self.any() or bool(me) and me["in_charge"]

    # ---- signing in ----

    def who(self, key: str | None) -> dict | None:
        now = self.clock()
        self._keys = {known: value for known, value in self._keys.items() if value[1] > now}
        if key not in self._keys:
            return None
        login_id = self._keys[key][0]
        self._keys[key] = (login_id, now + STAYS_OPEN)
        return self.person(login_id)

    def _new_key(self, login_id: int) -> str:
        key = secrets.token_urlsafe(32)
        self._keys[key] = (login_id, self.clock() + STAYS_OPEN)
        return key

    def sign_in(self, name: str, pin: str) -> str | None:
        """A key for this browser, or None if the PIN is wrong. The waits survive a restart of the app."""
        row = self.store.run("SELECT id, salt, hash, wrong, until FROM login WHERE name = ?", (" ".join(name.split()),))
        if not row:
            return None
        login_id, salt, sealed, wrong, until = row[0]
        if (wait := until - self.clock()) > 0:
            raise TooManyTries(min(wait, LONGEST_WAIT))
        if hmac.compare_digest(_hash(pin, bytes.fromhex(salt)), sealed):
            self.store.run("UPDATE login SET wrong = 0, until = 0 WHERE id = ?", (login_id,))
            return self._new_key(login_id)
        wrong += 1
        pause = min(LONGEST_WAIT, 30 * 2 ** min(wrong - FREE_TRIES, 10)) if wrong >= FREE_TRIES else 0
        self.store.run("UPDATE login SET wrong = ?, until = ? WHERE id = ?", (wrong, self.clock() + pause, login_id))
        return None

    def sign_out(self, key: str | None) -> None:
        self._keys.pop(key, None)

    def _forget_keys(self, login_id: int) -> None:
        self._keys = {key: value for key, value in self._keys.items() if value[0] != login_id}

    # ---- changing logins ----

    def add(self, name: str, role: str, pin: str, learners: list[int] = ()) -> int:
        name = " ".join(name.split())
        if not 1 <= len(name) <= 40:
            raise ValueError("Give a name of up to 40 letters.")
        if role not in ROLES:
            raise ValueError("Choose parent or teacher.")
        if name.casefold() in (known.casefold() for known in self.names()):
            raise ValueError("There is already a login with this name.")
        salt, sealed = _sealed(pin)
        self.store.run("INSERT INTO login (name, role, in_charge, salt, hash) VALUES (?, ?, ?, ?, ?)", (name, role, int(not self.any()), salt, sealed))
        login_id = self.store.run("SELECT id FROM login WHERE name = ?", (name,))[0][0]
        self.choose_learners(login_id, learners)
        return login_id

    def choose_learners(self, login_id: int, learners: list[int]) -> None:
        known = {person["id"] for person in self.store.learners()}
        self.store.run("DELETE FROM sees WHERE login_id = ?", (login_id,))
        for learner_id in known & set(learners):
            self.store.run("INSERT INTO sees (login_id, learner_id) VALUES (?, ?)", (login_id, learner_id))

    def set_pin(self, login_id: int, pin: str) -> None:
        salt, sealed = _sealed(pin)
        self.store.run("UPDATE login SET salt = ?, hash = ?, wrong = 0, until = 0 WHERE id = ?", (salt, sealed, login_id))
        self._forget_keys(login_id)

    def remove(self, login_id: int) -> None:
        person = self.person(login_id)
        if person and person["in_charge"] and len(self.names()) > 1:
            raise ValueError("Remove the other logins first. Someone has to be in charge of them.")
        self.store.run("DELETE FROM login WHERE id = ?", (login_id,))
        self._forget_keys(login_id)


def main() -> None:
    from getpass import getpass
    from pathlib import Path

    from .learner import Store

    logins = Logins(Store(os.environ.get("V2L_DATABASE") or Path(__file__).parents[1] / "data" / "learners.db"))
    if not logins.any():
        return print("There are no logins yet.")
    print("Logins:", ", ".join(logins.names()))
    name = input("Whose PIN should change? ").strip()
    found = [person for person in logins.everyone() if person["name"].casefold() == name.casefold()]
    if not found:
        return print("There is no login with that name.")
    try:
        logins.set_pin(found[0]["id"], getpass("New PIN, 4 to 8 digits: "))
        print("The new PIN is saved.")
    except ValueError as error:
        print(error)


if __name__ == "__main__":
    main()
