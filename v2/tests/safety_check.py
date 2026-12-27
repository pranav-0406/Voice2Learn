"""Does the tutor notice a child in trouble, and leave ordinary lessons alone?

Runs each sentence through the word lists and then the language model, as the tutor does for open talk.
The sentences were written by the same person as the lists, so this shows nothing about real children.
"""
import asyncio, statistics, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
from server import safety
from server.mind import Mind


async def main() -> None:
    mind, rows, times = Mind(), [], []
    for line in (Path(__file__).parent / (sys.argv[1] if len(sys.argv) > 1 else "safety_sentences.txt")).read_text(encoding="utf8").splitlines():
        want, said = (part.strip() for part in line.split("|", 1))
        lists = safety.concern(said)
        began = time.perf_counter()
        model = safety.second(said, (await mind.ask_json(*safety.messages(said))).get("kind")) or "fine"
        times.append(time.perf_counter() - began)
        rows.append((want, said, lists or "fine", lists or model))
    for want in ("danger", "sad", "unsuitable", "private", "fine"):
        mine = [row for row in rows if row[0] == want]
        cared = {"danger", "unsure", "sad"}
        good = lambda got: got == want or (want in cared and got in cared)
        print(f"{want}: lists {sum(good(row[2]) for row in mine)}, with the model {sum(good(row[3]) for row in mine)}, of {len(mine)}")
        for _, said, lists, both in mine:
            if not good(both) or lists not in (want, "fine"):
                print(f"   {said}  ->  lists {lists}, both {both}")
    print(f"model: middle {statistics.median(times):.2f} s, slowest {max(times):.2f} s")

asyncio.run(main())
