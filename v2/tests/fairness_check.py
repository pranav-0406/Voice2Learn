"""Compares ways of tracking weak topics when some answers are misheard.

  python tests/fairness_check.py fit docs/data/hearing.csv       fits and tests the doubt
  python tests/fairness_check.py compare docs/data/hearing.csv   simulates students
  python tests/fairness_check.py spread docs/data/hearing.csv    how much the result depends on these recordings

The hearing file comes from hearing_check.py: computer voices, spoiled on purpose, and heard by the
app's own speech recognition. The students are simulated too. A simulated student either knows a
topic or does not, so a wrong label can be counted. Neither part says how often real children are
misheard. To avoid flattering the new method, the doubt of each recording comes from a fit that
never saw that voice.
"""
import csv, sys
from collections import defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parents[1]))
from server import hearing
from server.learner import NO_USE, trace

SEED, STUDENTS = 20261227, 4000
GROUPS = {"clear": ("clean",), "some trouble": ("noise", "quiet"), "hard to hear": ("loud noise", "muffled", "slow and muffled", "start lost", "end lost")}


# ---- how much to doubt ----

def read(path: str) -> list[dict]:
    rows = list(csv.DictReader(open(path, encoding="utf-8")))
    for row in rows:
        row["matched"] = row["option"] != ""
        if row["matched"]:
            row["clearness"], row["misheard"] = float(row["clearness"]), row["option"] != row["meant"]
    return rows


def fit(rows: list[dict]) -> tuple[float, float]:
    """Logistic regression of "misheard" on clearness, with a small pull towards no effect."""
    x = np.array([[1, -row["clearness"]] for row in rows])
    y = np.array([row["misheard"] for row in rows], float)
    weights, pull = np.zeros(2), np.diag([0, 0.01])
    for _ in range(50):
        p = 1 / (1 + np.exp(-x @ weights))
        weights += np.linalg.solve(x.T * (p * (1 - p)) @ x + pull, x.T @ (y - p) - pull @ weights)
    return float(weights[0]), float(weights[1])


def doubt(clearness: float, start: float, steepness: float) -> float:
    return 1 / (1 + np.exp(-(start - steepness * clearness)))


def with_unseen_doubt(rows: list[dict]) -> list[dict]:
    """Gives each recording the doubt from a fit on the other voices."""
    matched = [row for row in rows if row["matched"]]
    for voice in {row["voice"] for row in rows}:
        numbers = fit([row for row in matched if row["voice"] != voice])
        for row in matched:
            if row["voice"] == voice:
                row["doubt"] = doubt(row["clearness"], *numbers)
    return matched


def area(scores: np.ndarray, positive: np.ndarray) -> float:
    """The chance that a random positive case scores higher than a random negative one. 0.5 is useless."""
    values, place = np.unique(scores, return_inverse=True)
    counts = np.bincount(place)
    ranks = (np.cumsum(counts) - (counts - 1) / 2)[place]
    n = positive.sum()
    return float((ranks[positive].sum() - n * (n + 1) / 2) / (n * (len(scores) - n)))


def show_fit(rows: list[dict]) -> None:
    print("| Sound | Recordings | No choice recognised | Choice recognised | Of these, the wrong one |\n| --- | --- | --- | --- | --- |")
    for how in dict.fromkeys(row["spoiled"] for row in rows):
        these = [row for row in rows if row["spoiled"] == how]
        found = [row for row in these if row["matched"]]
        wrong = sum(row["misheard"] for row in found)
        print(f"| {how} | {len(these)} | {len(these) - len(found)} | {len(found)} | {wrong} ({wrong / max(1, len(found)):.0%}) |")
    matched = with_unseen_doubt(rows)
    doubts, wrong = np.array([row["doubt"] for row in matched]), np.array([row["misheard"] for row in matched])
    print(f"\nAll matched: {len(matched)}, misheard {wrong.sum()} ({wrong.mean():.1%})")
    print(f"On voices the fit never saw: area under the curve {area(doubts, wrong):.3f}, squared error {np.mean((doubts - wrong) ** 2):.4f}, against {np.mean((wrong.mean() - wrong) ** 2):.4f} for one average doubt")
    print("\n| Doubt given | Answers | Really misheard |\n| --- | --- | --- |")
    for low, high in ((0, 0.02), (0.02, 0.05), (0.05, 0.1), (0.1, 0.2), (0.2, 0.4), (0.4, 1.01)):
        inside = (doubts >= low) & (doubts < high)
        if inside.any():
            print(f"| {low:.0%} to {min(high, 1):.0%} | {inside.sum()} | {wrong[inside].sum()} ({wrong[inside].mean():.0%}) |")
    print("\nFit on all voices: START, STEEPNESS = %.2f, %.2f" % fit(matched))
    print(f"In the app now:    START, STEEPNESS = {hearing.START}, {hearing.STEEPNESS}")


# ---- simulated students ----

def answers(pools: dict, group: str, knows: bool, count: int, pick: np.random.Generator, world: dict) -> tuple[list[dict], bool]:
    """The recordings one student makes for `count` questions, and whether they know the topic at the end."""
    made = []
    for _ in range(count):
        meant_right = pick.random() < (1 - world["slip"] if knows else world["guess"])
        pool = pools[group, meant_right]
        # Three goes at being understood at all, then they move on, as with "skip".
        first = next((one for one in (pool[pick.integers(len(pool))] for _ in range(3)) if one["matched"]), None)
        if first:
            found = [one for one in (pool[pick.integers(len(pool))] for _ in range(6)) if one["matched"]]
            made.append({"first": first, "again": found[0] if found else first, "yes_slips": pick.random() < world["yes_misheard"]})
        knows = knows or pick.random() < world["learns"]
    return made, knows


def track(made: list[dict], method: str, doubted, average: float) -> tuple[float | None, str, int]:
    """The estimate, the label and how many extra questions "Is that your answer?" cost."""
    rows, asked = [], 0
    for answer in made:
        chosen, unsure = answer["first"], doubted(answer["first"]["doubt"])
        if "asks" in method and unsure >= hearing.ASK_FROM:
            asked += 1
            if (chosen["option"] == chosen["meant"]) != answer["yes_slips"]:
                unsure = hearing.after_yes(unsure)
            else:
                chosen = answer["again"]
                unsure = doubted(chosen["doubt"])
        unsure = unsure if "own" in method else average if "same" in method else 0.0
        rows.append(("topic", chosen["option"] == chosen["correct"], "answer", unsure))
    topic = trace(rows).get("topic")
    return (topic.known, topic.level, asked) if topic else (None, "not enough answers yet", asked)


METHODS = {"now": "Present method", "same": "Same doubt for every answer", "own": "Own doubt for each answer", "asks": "Asks when unsure, then as now", "own, asks": "Own doubt, and asks (built)"}
USUAL = {"slip": 0.10, "guess": 1 / 3, "learns": 0.0, "yes_misheard": 0.05}


def run(rows: list[dict], count: int, world: dict = USUAL, doubted=lambda value: value, methods=METHODS, groups=GROUPS, students: int = STUDENTS) -> dict:
    pools = {(group, right): [row for row in rows if row["spoiled"] in hows and (row["meant"] == row["correct"]) == right] for group, hows in GROUPS.items() for right in (True, False)}
    average = float(np.mean([row["misheard"] for row in rows if row["matched"]]))
    result = {}
    for group in groups:
        for start in (True, False):
            pick = np.random.default_rng([SEED, count, list(GROUPS).index(group), start])
            for _ in range(students):
                made, knows = answers(pools, group, start, count, pick, world)
                for method in methods:  # every method hears exactly the same recordings
                    result.setdefault((method, group, knows), []).append(track(made, method, doubted, average))
    return result


def share(cases: list[tuple], *levels: str) -> str:
    return f"{np.mean([case[1] in levels for case in cases]):.1%}"


UNDECIDED = ("not enough answers yet", "not heard clearly")


def table(result: dict, methods, groups) -> None:
    print("| Speech | Method | Knows it, called weak | Knows it, no verdict | Does not know it, called weak | Does not know it, called fine | Does not know it, no verdict | Extra questions for each answer |\n| --- | --- | --- | --- | --- | --- | --- | --- |")
    for group in groups:
        for method in methods:
            knows, lacks = result[method, group, True], result[method, group, False]
            asked = np.mean([case[2] for case in knows + lacks]) / result["count"]
            print(f"| {group} | {METHODS[method]} | {share(knows, 'needs practice')} | {share(knows, *UNDECIDED)} | {share(lacks, 'needs practice')} | {share(lacks, 'getting there', 'strong')} | {share(lacks, *UNDECIDED)} | {asked:.2f} |")
    print("\nTelling the two kinds of student apart, whatever the cut-off (0.5 is useless, 1 is perfect), all speech groups together:")
    for method in methods:
        cases = [(case[0] if case[0] is not None else 0.3, knows) for (name, _, knows), found in ((key, value) for key, value in result.items() if key != "count") if name == method for case in found]
        print(f"- {METHODS[method]}: {area(np.array([case[0] for case in cases]), np.array([case[1] for case in cases])):.3f}")


def compare(rows: list[dict]) -> None:
    with_unseen_doubt(rows)
    for count in (3, 5, 8):
        print(f"\n### {count} questions on a topic\n")
        table(run(rows, count) | {"count": count}, METHODS, GROUPS)
    two, shuffled = ("now", "own", "own, asks"), np.random.default_rng(SEED).permutation([row["doubt"] for row in rows if row["matched"]])
    mixed = dict(zip([id(row) for row in rows if row["matched"]], shuffled))
    trials = {
        "Doubt twice as high as it should be": (USUAL, lambda value: min(NO_USE, value * 2)),
        "Doubt half as high as it should be": (USUAL, lambda value: value / 2),
        "Careless students: a quarter of known answers are slips": (USUAL | {"slip": 0.25}, lambda value: value),
        "Good guessers: right half the time without knowing": (USUAL | {"guess": 0.5}, lambda value: value),
        "Students learn while they answer (12% each time)": (USUAL | {"learns": 0.12}, lambda value: value),
        "\"Yes\" and \"no\" misheard one time in four": (USUAL | {"yes_misheard": 0.25}, lambda value: value),
    }
    for name, (world, doubted) in trials.items():
        print(f"\n### {name}, 5 questions\n")
        table(run(rows, 5, world, doubted, two) | {"count": 5}, two, GROUPS)
    print("\n### Doubt that means nothing (shuffled between recordings), 5 questions\n")
    table(run([row | {"doubt": mixed.get(id(row))} for row in rows], 5, methods=two) | {"count": 5}, two, GROUPS)


def spread(rows: list[dict], times: int = 60) -> None:
    """Draws the 122 questions again with replacement, refits, and repeats. Thousands of students cannot make up for few recordings."""
    pick, by_question = np.random.default_rng(SEED), defaultdict(list)
    for row in rows:
        by_question[row["question"]].append(row)
    names, methods, changes = sorted(by_question), ("now", "own, asks"), defaultdict(list)
    for _ in range(times):
        drawn = [dict(row) for name in pick.choice(names, len(names)) for row in by_question[name]]
        with_unseen_doubt(drawn)
        result = run(drawn, 5, methods=methods, students=1000)
        for group in GROUPS:
            for knows in (True, False):
                now, new = (np.mean([case[1] == "needs practice" for case in result[method, group, knows]]) for method in methods)
                changes[group, knows].append(new - now)
    print("Change in the share called weak, built minus present, 5 questions, in percentage points:\n\n| Speech | Student | Middle | 95% of draws |\n| --- | --- | --- | --- |")
    for (group, knows), found in changes.items():
        low, middle, high = np.percentile(np.array(found) * 100, (2.5, 50, 97.5))
        print(f"| {group} | {'knows it' if knows else 'does not know it'} | {middle:+.1f} | {low:+.1f} to {high:+.1f} |")


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] in ("fit", "compare", "spread"):
        {"fit": show_fit, "compare": compare, "spread": spread}[sys.argv[1]](read(sys.argv[2]))
    else:
        sys.exit(__doc__)
