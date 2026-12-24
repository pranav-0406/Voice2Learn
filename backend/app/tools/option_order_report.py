"""Prints how often a learner is right by always choosing one position.

Run from `backend`:  python -m app.tools.option_order_report

It uses the bundled questions and made-up learner ids. No database is opened. The two tables
answer different questions: "as written" is exact, and "as shown" is a sample whose size and
seed are printed.
"""

import random
from collections import Counter
from uuid import UUID

from app.db.seed import ALL_QUESTIONS
from app.quiz.grading import same_answer
from app.quiz.option_order import fixed_order_reason, presented_order

LEARNERS = 1_000
SEED = 20261225


def _right_place(question: dict, options: list[str]) -> int:
    accepted = {same_answer(answer) for answer in question["accepted_answers"]}
    return next(index for index, option in enumerate(options) if same_answer(option) in accepted)


def _table(title: str, places: Counter, shown: int) -> None:
    print(title)
    for index, letter in enumerate("ABCD"):
        print(f"  always {letter}: {places[index]:6} of {shown} right, {places[index] / shown:.1%}")


def main() -> None:
    fixed = {q["id"]: reason for q in ALL_QUESTIONS if (reason := fixed_order_reason(q["prompt"], q["choices"]))}
    chance = sum(1 / len(question["choices"]) for question in ALL_QUESTIONS) / len(ALL_QUESTIONS)
    print(f"{len(ALL_QUESTIONS)} questions, {chance:.1%} expected from a random guess")
    print(f"kept in their written order: {fixed or 'none'}")
    _table("As written", Counter(_right_place(q, q["choices"]) for q in ALL_QUESTIONS), len(ALL_QUESTIONS))

    source = random.Random(SEED)
    places: Counter = Counter()
    for _ in range(LEARNERS):
        learner = str(UUID(int=source.getrandbits(128), version=4))
        for q in ALL_QUESTIONS:
            places[_right_place(q, presented_order(learner, q["id"], q["prompt"], q["choices"]))] += 1
    _table(f"As shown to {LEARNERS} learners (seed {SEED})", places, LEARNERS * len(ALL_QUESTIONS))


if __name__ == "__main__":
    main()
