"""Summarise the Sprint 2.5 benchmark.  Usage: python summarise.py results-2026-12-23.jsonl"""

import json
import statistics
import sys

with open(sys.argv[1], encoding="utf-8") as file:
    rows = [json.loads(line) for line in file]
versions = list(dict.fromkeys(row["arm"] for row in rows))
sessions = list(dict.fromkeys(row["session"] for row in rows))


def times(selected):
    values = sorted(row["reachedMs"] for row in selected if row["correct"] and row["reachedMs"])
    if not values:
        return "no timing"
    p95 = values[min(len(values) - 1, int(len(values) * 0.95))]
    return f"median {statistics.median(values) / 1000:.1f} s, p95 {p95 / 1000:.1f} s"


def line(selected):
    return (
        f"correct {sum(row['correct'] for row in selected)}/{len(selected)}, "
        f"wrong action {sum(row['incorrectAction'] for row in selected)}, "
        f"nothing done {sum(row['falseRejection'] for row in selected)}, {times(selected)}"
    )


for phase in ("calibration", "evaluation"):
    for version in versions:
        print(phase, version, line([r for r in rows if r["arm"] == version and r["phase"] == phase]))
print()
for session in sessions:
    for version in versions:
        chosen = [r for r in rows if r["arm"] == version and r["session"] == session and r["phase"] == "evaluation"]
        print(f"{session:21} {version:11} {line(chosen)}, wait after {chosen[-1]['paceAfter']['waitMs']} ms")
print("\nNot correct:")
for row in rows:
    if not row["correct"]:
        print(row["arm"], row["session"], row["step"], row["voice"], row["clip"], "expected", row["expected"],
              "actual", row["actual"], "heard", row["heard"])
