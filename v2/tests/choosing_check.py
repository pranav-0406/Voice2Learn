"""Measures choosing a lesson and noticing explained ideas with the real model. Needs Ollama."""
import asyncio, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parents[1]))
from server.learner import Store
from server.lessons import load
from server.mind import Mind
from server.tutor import Tutor

LESSONS = load()
CHOOSING = [("I would rather do maths", "subject", "maths"), ("the one about angles", "lesson", "Lines and angles"), ("social science please", "subject", "social science"),
            ("I want to learn about camels", "lesson", "The world of animals"), ("how plants eat", "lesson", "The world of plants"), ("lakhs and crores", "lesson", "Large numbers"),
            ("tell me about Ashoka", "lesson", "What is history?"), ("food and vitamins", "lesson", "Health and hygiene"), ("something else", "subject", None), ("you pick one", "subject", "any"),
            ("the planets", "lesson", "The solar system"), ("bar graphs", "lesson", "Collecting data"), ("can we do English", "subject", "English"), ("I like computers", "lesson", "Meet the computer"),
            ("the old city with the big bath", "lesson", "The Indus cities"), ("not this, another one", "subject", None),
            ("what topics are there", "subject", None), ("show me the topics", "subject", None), ("which topics can I learn", "subject", None), ("show the list", "subject", None), ("surprise me", "subject", "any")]
# lesson, what the learner explains, the ideas (from 0) that must be noticed, and ideas that must not
TEACHING = [("maths-geometry", "parallel lines never meet, like railway tracks, and perpendicular lines make a corner of ninety degrees", {1}, {0}),
            ("maths-geometry", "a right angle is ninety degrees and an acute angle is smaller than that", {2}, {0, 1}),
            ("science-matter-basics", "a solid keeps its shape because the particles are close together", {1}, {2, 4}),
            ("science-matter-basics", "gas particles fly about and fill the whole space and liquids take the shape of the glass", {2, 3}, {1}),
            ("science-matter-basics", "it was about matter and solids and liquids", set(), {2, 3, 4}),
            ("science-matter-basics", "gases keep their own shape and never move", set(), {3}),
            ("science-world-of-plants", "leaves use sunlight and water and carbon dioxide to make glucose", {1}, {0, 2}),
            ("social-universe-solar-system", "the earth spins and that makes day and night", {2}, {0}),
            ("english-sea-turtles", "turtles come to the beach to lay eggs and thousands come together, it is called arribada", {2}, {1})]

async def main():
    tutor = Tutor(LESSONS, Store(":memory:"), Mind()); good = 0
    for words, key, wanted in CHOOSING:
        got = await tutor._find_lesson(words, [lesson["title"] for lesson in LESSONS.values()])
        ok = got.get(key, "-") == wanted; good += ok
        if not ok: print("MISS", words, "->", got)
    print(f"choosing: {good}/{len(CHOOSING)}"); good = 0
    for lesson, words, must, mustnot in TEACHING:
        got = await tutor._ideas(words, LESSONS[lesson]["parts"])
        ok = must <= got and not mustnot & got; good += ok
        if not ok: print("MISS", words, "->", got, "wanted", must)
    print(f"teaching back: {good}/{len(TEACHING)}")
asyncio.run(main())
