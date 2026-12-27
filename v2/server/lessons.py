"""Reads the lessons from server/lessons/*.txt. The format is described in docs/LESSONS.md."""

from __future__ import annotations

from pathlib import Path

FOLDER = Path(__file__).parent / "lessons"
SUBJECT_NAMES = {"science": "science", "mathematics": "maths", "english": "English", "social_science": "social science"}


class LessonError(ValueError):
    """A lesson file is not written correctly."""


def parse(text: str, subject: str) -> list[dict]:
    lessons: list[dict] = []
    for number, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        mark, rest = line[0], line[1:].strip()
        try:
            if mark == "#":
                lesson_id, title, *note = (part.strip() for part in rest.split("|"))
                if note not in ([], ["draft"]):
                    raise ValueError
                lessons.append({"id": lesson_id, "subject": subject, "title": title, "draft": bool(note), "parts": [], "quiz": []})
            elif mark == "=":
                scene, name = (part.strip() for part in rest.rsplit("|", 1))
                lessons[-1]["parts"].append({"scene": scene, "name": name, "teach": "", "ask": ""})
            elif mark == "?":
                lessons[-1]["parts"][-1]["ask"] = rest
            elif mark == "Q":
                lessons[-1]["quiz"].append({"prompt": rest, "right": "", "wrong": [], "hint": "", "because": ""})
            elif mark == "+":
                lessons[-1]["quiz"][-1]["right"] = rest
            elif mark == "-":
                lessons[-1]["quiz"][-1]["wrong"].append(rest)
            elif mark == "~":
                lessons[-1]["quiz"][-1]["hint"] = rest
            elif mark == "!":
                lessons[-1]["quiz"][-1]["because"] = rest
            else:
                lessons[-1]["parts"][-1]["teach"] = (lessons[-1]["parts"][-1]["teach"] + " " + line).strip()
        except (IndexError, ValueError) as error:
            raise LessonError(f"{subject}, line {number}: {line[:60]}") from error
    for at, lesson in enumerate(lessons):
        check(lesson)
        for order, question in enumerate(lesson["quiz"]):
            # Spread the right answers over A, B and C, the same way every time.
            place = (at + 2 * order + 1) % 3
            choices = list(question.pop("wrong"))
            choices.insert(place, question.pop("right"))
            question |= {"choices": choices, "correct": place, "id": f"{lesson['id']}/{order + 1}"}
    return lessons


def check(lesson: dict) -> None:
    where = lesson["id"]
    if not lesson["parts"] or not lesson["quiz"]:
        raise LessonError(f"{where} needs at least one part and one question")
    for part in lesson["parts"]:
        if not (part["teach"] and part["ask"]):
            raise LessonError(f"{where}, part '{part['name']}' needs its text and a question starting with ?")
    for question in lesson["quiz"]:
        if not (question["right"] and len(question["wrong"]) == 2 and question["hint"] and question["because"]):
            raise LessonError(f"{where}, '{question['prompt']}' needs one +, two -, one ~ and one !")


def load(folder: Path = FOLDER) -> dict[str, dict]:
    lessons: dict[str, dict] = {}
    for subject in SUBJECT_NAMES:
        files = [folder / f"{subject}.txt", folder / f"{subject}_drafts.txt"]
        for lesson in (lesson for file in files if file.exists() for lesson in parse(file.read_text("utf8"), subject)):
            if lesson["id"] in lessons:
                raise LessonError(f"{lesson['id']} is used twice")
            lessons[lesson["id"]] = lesson
    return lessons
