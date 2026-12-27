"""Asks for lessons with the sentences the first app was tested with. Needs Ollama.

Run it from the v2 folder: .venv\\Scripts\\python tests\\first_app_check.py
"""
import asyncio
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parents[1]))
from server.learner import Store
from server.lessons import load
from server.mind import Mind
from server.tutor import Tutor


async def main() -> None:
    lessons = load()
    titles = {lesson["title"]: key for key, lesson in lessons.items()}
    rows = [line.split(" | ", 1) for line in Path(__file__).with_name("first_app_sentences.txt").read_text("utf8").splitlines() if line and line[0] != "#"]
    mind, right = Mind(), 0
    # The first app had one lesson for each unit. The new drafts split two of those units.
    unit = {"science-world-of-animals": 0, "science-health-hygiene": 6}
    drafts = [key for key, lesson in lessons.items() if lesson["draft"]]
    for wanted, sentence in rows:
        tutor = Tutor(lessons, Store(":memory:"), mind)
        tutor.lesson = {"id": "", "title": "", "parts": []}
        named = tutor._names_lesson(sentence)
        found = named["id"] if named else titles.get((await tutor._find_lesson(sentence, list(titles))).get("lesson"))
        fine = {wanted, *(drafts[unit[wanted]:unit[wanted] + 6] if wanted in unit else [])}
        right += found in fine
        if found not in fine:
            print(f"wanted {wanted}, got {found}: {sentence}")
    print(f"{right} of {len(rows)}")


asyncio.run(main())
