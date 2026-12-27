"""Measures how often the local model understands ordinary speech. Needs Ollama running.

The sentences are written by hand, so this is a synthetic check, not evidence about learners.
Usage: python tests/understanding_check.py [hello lesson quiz done] [-v]
"""
import asyncio, json, os, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parents[1]))
from server.mind import Meaning, Mind, MindUnavailable

from server.lessons import load
L = load()["science-matter-basics"]
ORDER = [["Liquid", "Solid", "Gas"], ["Colour", "Shadow", "Container"], ["Its particles spread out", "It has a fixed shape", "It has no mass"], ["Freezing", "Heating", "Breaking"], ["Its particles move freely, far apart", "It has no particles", "Its particles stay close together and only vibrate"]]
hello = {"mode": "hello", "lesson": L["title"]}
def part(n): p = L["parts"][n-1]; return {"mode": "lesson", "part": n, "parts": 5, "name": p["name"], "ask": p["ask"]}
def quiz(n, pending=None): q = L["quiz"][n-1]; return {"mode": "quiz", "prompt": q["prompt"], "choices": ORDER[n-1], "pending": pending}
done = {"mode": "done", "lesson": L["title"]}

# (situation, words, accepted actions, expected option or part)
CASES = [
 (hello, "hello", {"talk"}, None), (hello, "hey there", {"talk"}, None), (hello, "namaste", {"talk"}, None), (hello, "hi, who are you?", {"talk"}, None), (hello, "yeah let's go", {"next"}, None),
 (hello, "I'm ready", {"next"}, None), (hello, "can we do the quiz straight away", {"start_quiz"}, None),
 (hello, "what are we going to learn today", {"talk"}, None), (hello, "good morning", {"talk"}, None),
 (part(1), "um my my table", {"next"}, None), (part(1), "wait what is mass", {"talk"}, None), (part(1), "okay carry on", {"next"}, None),
 (part(1), "sorry I didn't catch that", {"repeat"}, None), (part(1), "is light matter?", {"talk"}, None),
 (part(2), "a brick", {"next"}, None), (part(2), "why do they shake", {"talk"}, None), (part(2), "go back to the one before", {"back"}, None),
 (part(3), "I had some orange juice", {"next"}, None), (part(3), "tell me about gases", {"next", "change_lesson"}, None), (part(3), "is honey a liquid", {"talk"}, None),
 (part(3), "I'm tired", {"talk"}, None), (part(3), "I don't get it", {"simpler"}, None),
 (part(4), "inside a football", {"next"}, None), (part(4), "say it again please", {"repeat"}, None), (part(4), "give me a minute", {"talk"}, None),
 (part(5), "yes let's try the questions", {"start_quiz"}, None), (part(5), "can I hear about solids again", {"change_lesson", "repeat", "back", "simpler"}, None), (part(5), "yes", {"start_quiz", "next"}, None),
 (quiz(1), "solid", {"choose"}, 1), (quiz(1), "option b", {"choose"}, 1), (quiz(1), "the second one", {"choose"}, 1), (quiz(1), "I'll go with gas", {"choose"}, 2),
 (quiz(1), "see", {"choose", "unsure_choice"}, 2), (quiz(1), "liquid", {"choose"}, 0), (quiz(3), "its shape is fixed", {"choose"}, 1), (quiz(4), "if you smash it", {"choose"}, 2), (quiz(4), "put it in the freezer", {"choose"}, 0), (quiz(2), "how dark it makes the ground", {"choose"}, 1), (quiz(3), "um fixed fixed shape", {"choose"}, 1), (quiz(1), "maybe liquid?", {"unsure_choice"}, 0), (quiz(1), "I don't know", {"hint"}, None), (quiz(1), "the last one", {"choose"}, 2),
 (quiz(1), "hello", {"talk"}, None), (quiz(1), "read the question again", {"repeat"}, None), (quiz(1), "A", {"choose"}, 0),
 (quiz(2), "the thing you pour it into", {"choose"}, 2), (quiz(2), "con con container", {"choose"}, 2), (quiz(2), "its color", {"choose"}, 0), (quiz(2), "what's a container", {"talk"}, None),
 (quiz(2), "can you help me", {"hint"}, None), (quiz(2, 1), "yes", {"choose"}, 1), (quiz(2, 1), "no, the container one", {"choose"}, 2), (quiz(2, 0), "yeah that one", {"choose"}, 0),
 (quiz(3), "because they spread out everywhere", {"choose"}, 0), (quiz(3), "it doesn't weigh anything", {"choose"}, 2), (quiz(3), "skip this one", {"skip"}, None),
 (quiz(4), "when you make it hot", {"choose"}, 1), (quiz(4), "is it freezing", {"unsure_choice"}, 0), (quiz(4), "heating", {"choose"}, 1), (quiz(4), "what is water vapour", {"talk"}, None),
 (quiz(5), "they're packed tight and just wiggle", {"choose"}, 2), (quiz(5), "it doesn't have any particles", {"choose"}, 1), (quiz(5), "the first one", {"choose"}, 0), (quiz(5), "just tell me the answer", {"hint", "talk"}, None),
 (part(2), "can you ask me some questions", {"start_quiz"}, None), (part(3), "can I take the test", {"start_quiz"}, None), (part(4), "I would like a quiz", {"start_quiz"}, None),
 (done, "that was fun", {"talk"}, None), (done, "can I try the quiz again", {"start_quiz"}, None), (part(2), "can you explain that in an easier way", {"simpler"}, None), (part(3), "I want to do history now", {"change_lesson"}, None), (part(4), "can I explain it to you", {"teach_back"}, None),
 (done, "how am I doing", {"progress"}, None), (done, "what should I practise", {"progress"}, None), (quiz(4), "I don't want to do this quiz anymore", {"stop"}, None), (quiz(3), "wait no I mean it has no mass", {"choose"}, 2),
 (done, "bye", {"talk"}, None), (done, "explain liquids once more", {"change_lesson", "repeat", "simpler"}, None),
]

async def main():
    mind = Mind(model=os.environ.get("V2L_MODEL","gemma3:4b")); await mind.warm(); ok = total = 0; only = [a for a in sys.argv[1:] if a != '-v']; times = []
    for state, words, actions, extra in CASES:
        if only and state['mode'] not in only: continue
        total += 1
        t = time.perf_counter()
        try: m = await mind.decide(words, state)
        except MindUnavailable as e: m = Meaning(f'failed: {e}')
        times.append(time.perf_counter() - t)
        got = m.option
        good = m.action in actions and (extra is None or got == extra); ok += good
        if not good or "-v" in sys.argv: print("ok  " if good else "MISS", state["mode"], repr(words), "->", m.action, got)
    times.sort(); print(f"{ok}/{total} understood; median {times[len(times)//2]:.2f}s, slowest {times[-1]:.2f}s")
asyncio.run(main())
