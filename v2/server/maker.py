"""Turns a teacher's own text into a draft lesson. A person checks it before any learner hears it."""

from __future__ import annotations

from pathlib import Path
import re

from .lessons import LessonError, SUBJECT_NAMES, parse
from .matching import content
from .mind import Mind, spoken

LONGEST = 6000
_TEXT = {"type": "string", "maxLength": 420}
_SHORT = {"type": "string", "maxLength": 90}
FORM = {
    "type": "object", "required": ["parts", "quiz"],
    "properties": {
        "parts": {"type": "array", "minItems": 2, "maxItems": 4, "items": {
            "type": "object", "required": ["name", "teach", "ask", "emoji"],
            "properties": {"name": _SHORT, "teach": _TEXT, "ask": {"type": "string", "maxLength": 160}, "emoji": {"type": "string", "maxLength": 4}}}},
        "quiz": {"type": "array", "minItems": 3, "maxItems": 4, "items": {
            "type": "object", "required": ["question", "right", "wrong", "also_wrong", "hint", "because"],
            "properties": {"question": {"type": "string", "maxLength": 160}, "right": _SHORT, "wrong": _SHORT, "also_wrong": _SHORT,
                           "hint": {"type": "string", "maxLength": 200}, "because": {"type": "string", "maxLength": 200}}}},
    },
}
SYSTEM = """You turn a teacher's text into a short spoken lesson for an 11 year old in India.
Use only facts from the text. Never add a fact, name or number that is not in it.
Write for listening: short, plain sentences, with no lists, symbols, brackets or abbreviations.
parts: two to four ideas in the order of the text. Each has a short name in small letters, three or four sentences that teach it, one friendly question about the learner's own life or thoughts, and one emoji that shows it.
quiz: three or four questions. Each has one right answer and two answers that are clearly wrong. The answers are at most eight words. The hint helps without giving the answer. "because" explains the right answer in one sentence."""


def _plain(text: object) -> str:
    return spoken(re.sub(r"\s+", " ", str(text))).strip(" -=+~!?#") if text else ""


def _question(text: object) -> str:
    return _plain(text).rstrip(".") + "?"


async def draft(mind: Mind, title: str, source: str) -> tuple[str, list[str]]:
    """The draft in the format of the lesson files, and what a teacher should look at twice."""
    raw = await mind.ask_json([{"role": "system", "content": SYSTEM}, {"role": "user", "content": f"Title: {title}\n\nText:\n{source}"}], FORM, longest=1500, timeout=240)
    rows, doubts = [f"# {lesson_id(title)} | {_plain(title)}"], []
    known, numbers = content(source), set(re.findall(r"\d+", source))

    def check(text: str, label: str) -> None:
        said = content(text)
        strange = {word for word in re.findall(r"[a-z]+", text.lower()) if content(word) - known}
        if said and len(said - known) / len(said) > .5 or set(re.findall(r"\d+", text)) - numbers:
            doubts.append(f"{label} may say something your text does not: \"{text}\"" + (f" Look at: {', '.join(sorted(strange)[:5])}." if strange else ""))

    for part in raw.get("parts", []):
        name, emoji = _plain(part.get("name")).lower() or "the idea", str(part.get("emoji", "")).strip()
        picture = f"pic:{emoji}" if emoji and not re.search(r"[\w\s|]", emoji) else "mixed"
        teach = _plain(part.get("teach"))
        teach += "" if teach.endswith(".") else "."
        rows += [f"= {picture} | {name}", teach, f"? {_question(part.get('ask'))}"]
        for sentence in re.split(r"(?<=[.!?])\s+", teach):
            check(sentence, f"The part \"{name}\"")
    for item in raw.get("quiz", []):
        right, hint = _plain(item.get("right")).rstrip("."), _plain(item.get("hint"))
        rows += [f"Q {_question(item.get('question'))}", f"+ {right}", f"- {_plain(item.get('wrong')).rstrip('.')}", f"- {_plain(item.get('also_wrong')).rstrip('.')}",
                 f"~ {hint}", f"! {_plain(item.get('because'))}"]
        check(right, "An answer")
        if content(right) and content(right) <= content(hint):
            doubts.append(f"A hint gives the answer away: \"{hint}\"")
    return "\n".join(rows) + "\n", doubts


def lesson_id(title: str) -> str:
    return "own-" + (re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:50] or "lesson")


class OwnLessons:
    """Lessons that a teacher added on this computer. They live beside the learners' records."""

    def __init__(self, folder: Path | None, lessons: dict[str, dict]) -> None:
        self.folder, self.lessons = folder, lessons
        self.broken: list[str] = []
        for file in sorted(folder.glob("*.txt")) if folder and folder.is_dir() else []:
            try:
                self._use(file.stem.split("--")[0], file.read_text("utf8"))
            except (LessonError, OSError, UnicodeError) as error:
                self.broken.append(f"{file.name}: {error}")  # one bad file must not stop the app

    def _use(self, subject: str, text: str, replace: bool = True) -> dict:
        if subject not in SUBJECT_NAMES:
            raise LessonError("Choose a subject")
        found = parse(text, subject)
        if len(found) != 1:
            raise LessonError("Write exactly one lesson, starting with #")
        lesson = found[0]
        if not re.fullmatch(r"own-[a-z0-9-]{1,60}", lesson["id"]):
            raise LessonError("The first line must start with # own-")
        if not replace and lesson["id"] in self.lessons:
            raise FileExistsError(lesson["id"])
        self.lessons[lesson["id"]] = lesson
        return lesson

    def save(self, subject: str, text: str, replace: bool = False) -> dict:
        lesson = self._use(subject, text, replace)
        if self.folder:
            self.folder.mkdir(parents=True, exist_ok=True)
            for old in self.folder.glob(f"*--{lesson['id']}.txt"):
                old.unlink()
            (self.folder / f"{subject}--{lesson['id']}.txt").write_text(text, "utf8")
        return lesson

    def read(self, lesson_id: str) -> dict | None:
        file = next(iter(self.folder.glob(f"*--{lesson_id}.txt")), None) if self.folder and re.fullmatch(r"own-[a-z0-9-]+", lesson_id) else None
        return {"subject": file.stem.split("--")[0], "text": file.read_text("utf8")} if file else None

    def remove(self, lesson_id: str) -> bool:
        if not self.read(lesson_id):
            return False
        for file in self.folder.glob(f"*--{lesson_id}.txt"):
            file.unlink()
        self.lessons.pop(lesson_id, None)
        return True

    def listed(self) -> list[dict]:
        return [{"id": lesson["id"], "title": lesson["title"], "subject": SUBJECT_NAMES[lesson["subject"]]} for lesson in self.lessons.values() if lesson["id"].startswith("own-")]
