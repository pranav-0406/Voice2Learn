"""Set a new PIN for a learner, run by an adult on the computer that holds the database.

Use it when a PIN is forgotten, or when an older profile was created without one.
Lessons, points and answers are kept. Existing sessions for the learner end.

    python -m app.tools.set_learner_pin <nickname or learner id>
"""

from __future__ import annotations

import getpass
import sys

from app.core.config import get_settings
from app.core.security import hash_pin
from app.db.database import Database


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    database = Database(get_settings().database_path)
    learners = database.find_learners(sys.argv[1])
    if len(learners) != 1:
        print("No learner matches." if not learners else "Several learners match. Use the learner id:")
        for learner in learners:
            print(f"  {learner['id']}  {learner['nickname']}  created {learner['created_at'][:10]}")
        return 1
    pin = getpass.getpass("New PIN (4 to 6 digits): ")
    if not (pin.isascii() and pin.isdigit() and 4 <= len(pin) <= 6):
        print("The PIN must be 4 to 6 digits. Nothing was changed.")
        return 1
    if getpass.getpass("Repeat the PIN: ") != pin:
        print("The PINs did not match. Nothing was changed.")
        return 1
    if not database.set_learner_pin(learners[0]["id"], hash_pin(pin)):
        print("Another profile already uses that nickname. Nothing was changed.")
        return 1
    print(f"PIN updated for {learners[0]['nickname']}. Progress was kept.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
