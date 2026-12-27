"""Chooses questions to go over again. Each right answer in a row doubles the wait; a wrong one resets it."""

from __future__ import annotations

from datetime import date, datetime, timedelta

WAITS = (1, 2, 4, 8, 16, 32)  # days
MOST = 5


def schedule(rows: list[dict]) -> dict[str, date]:
    """The day on which each answered question is due again. Rows are in the order they happened."""
    streak: dict[str, int] = {}
    due: dict[str, date] = {}
    for row in rows:
        if key := row["question"]:
            streak[key] = min(streak.get(key, 0) + 1, len(WAITS) - 1) if row["right"] and row["kind"] == "answer" else 0
            due[key] = datetime.fromisoformat(row["at"]).astimezone().date() + timedelta(days=WAITS[streak[key]])
    return due


def due_now(rows: list[dict], known: set[str], today: date | None = None) -> list[str]:
    """Questions due today or earlier, the longest overdue first."""
    today = today or date.today()
    return sorted((key for key, day in schedule(rows).items() if key in known and day <= today), key=schedule(rows).get)


def choose(rows: list[dict], known: set[str], today: date | None = None) -> list[str]:
    """A short mixed set for a learner who asks to revise: what is due, then what comes due soonest."""
    due = schedule(rows)
    return sorted((key for key in due if key in known), key=due.get)[:MOST]
