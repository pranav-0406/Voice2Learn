"""The Voice2Learn server. Run it with: python -m server.main"""

from __future__ import annotations

import asyncio
import csv
import io
from contextlib import asynccontextmanager
import logging
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, WebSocket
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .ears import SpeechDetector, Transcriber
from .hearing import ASK_FROM
from .learner import ENOUGH_FOR_SUBJECT, Store, by_subject, weakest
from .lessons import SUBJECT_NAMES, LessonError, load
from .maker import LONGEST, OwnLessons, draft, lesson_id as id_for
from .pin import Door, TooManyTries
from .mind import Mind, MindUnavailable
from .revision import due_now, schedule
from .session import Session
from .tutor import Tutor, topic_map
from .voice import Voice, VoiceUnavailable

ROOT = Path(__file__).parents[1]
PORT = int(os.environ.get("V2L_PORT", "8420"))
HOSTS = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
logger = logging.getLogger("voice2learn")


class Draft(BaseModel):
    subject: str
    title: str = Field(min_length=3, max_length=80)
    text: str = Field(min_length=200, max_length=LONGEST)


class Pin(BaseModel):
    pin: str = Field(max_length=20)


class Finished(BaseModel):
    subject: str
    text: str = Field(max_length=20000)
    replace: bool = False


def create_app(database: Path | str | None = None, mind: Mind | None = None, warm: bool = True) -> FastAPI:
    lessons = load()
    place = database or os.environ.get("V2L_DATABASE") or ROOT / "data" / "learners.db"
    store = Store(place)
    own = OwnLessons(None if place == ":memory:" else Path(place).parent / "lessons", lessons)
    for fault in own.broken:
        logger.warning("A lesson could not be used. %s", fault)
    mind, transcriber, voice = mind or Mind(), Transcriber(), Voice()
    ready = {"understanding": "starting", "hearing": "starting", "voice": "starting"}

    async def greet() -> None:
        await voice.prepare("Hello! I'm your tutor. You can just talk to me, the way you would talk to a teacher.")

    async def prepare() -> None:
        async def one(name: str, work, missing: type[Exception]) -> None:
            try:
                await work
                ready[name] = "ready"
            except missing:
                ready[name] = "missing"
            except Exception:
                logger.exception("%s could not start", name)
                ready[name] = "missing"
        await asyncio.gather(
            one("understanding", mind.warm(), MindUnavailable),
            one("hearing", asyncio.to_thread(transcriber.load), Exception),
            one("voice", greet(), VoiceUnavailable),
        )
        logger.info("Ready: %s", ready)

    @asynccontextmanager
    async def life(_: FastAPI):
        task = asyncio.create_task(prepare()) if warm else None
        yield
        if task:
            task.cancel()

    app = FastAPI(title="Voice2Learn", lifespan=life, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.store, app.state.ready = store, ready
    door = Door(store)
    KEY = f"v2l_key_{PORT}"

    @app.middleware("http")
    async def only_this_computer(request: Request, call_next):
        """Other websites open in the same browser must not read or change learner records."""
        if request.headers.get("host") not in HOSTS or (request.method != "GET" and request.headers.get("origin") not in {f"http://{host}" for host in HOSTS}):
            return JSONResponse({"detail": "Open this app on its own address."}, 403)
        if request.url.path.startswith(("/api/learners", "/api/lessons")) and not door.is_open(request.cookies.get(KEY)):
            return JSONResponse({"detail": "Enter the PIN on the Progress page first."}, 401)
        reply = await call_next(request)
        reply.headers["Content-Security-Policy"] = "default-src 'self'; connect-src 'self' ws://127.0.0.1:* ws://localhost:*; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'"
        reply.headers["X-Content-Type-Options"] = "nosniff"
        reply.headers["Cache-Control"] = "no-cache"
        return reply

    @app.get("/api/ready")
    async def readiness() -> dict:
        return ready

    def give(key: str) -> JSONResponse:
        reply = JSONResponse({"has_pin": True, "open": True})
        reply.set_cookie(KEY, key, httponly=True, samesite="strict")
        return reply

    @app.get("/api/pin")
    def pin_state(request: Request) -> dict:
        return {"has_pin": door.has_pin, "open": door.is_open(request.cookies.get(KEY))}

    @app.post("/api/pin")
    def choose_pin(wanted: Pin, request: Request) -> JSONResponse:
        if not door.is_open(request.cookies.get(KEY)):
            raise HTTPException(401, "Enter the present PIN first.")
        try:
            return give(door.choose(wanted.pin))
        except ValueError as error:
            raise HTTPException(422, str(error))

    @app.post("/api/pin/unlock")
    def unlock(wanted: Pin) -> JSONResponse:
        try:
            key = door.unlock(wanted.pin)
        except TooManyTries as error:
            raise HTTPException(429, f"Too many wrong tries. Try again in {error.wait} seconds.")
        if not key:
            raise HTTPException(403, "That PIN is not right.")
        return give(key)

    @app.delete("/api/pin")
    def remove_pin(request: Request) -> dict:
        if not door.is_open(request.cookies.get(KEY)):
            raise HTTPException(401, "Enter the present PIN first.")
        door.remove()
        return {"has_pin": False, "open": True}

    @app.get("/api/learners")
    def learners() -> list[dict]:
        return store.learners()

    @app.get("/api/learners/{learner_id}")
    def report(learner_id: int) -> dict:
        person = store.learner(learner_id)
        if not person:
            raise HTTPException(404, "There is no such learner.")
        subjects = by_subject(store.topics(learner_id), lessons)
        weak = weakest(subjects)
        questions = {question["id"]: question for lesson in lessons.values() for question in lesson["quiz"]}
        rows = store.evidence(learner_id)
        latest: dict[str, dict] = {row["question"]: row for row in rows if row["question"] in questions}
        return {
            "learner": person,
            "weakest": SUBJECT_NAMES[weak.subject] if weak else None,
            "enough": ENOUGH_FOR_SUBJECT,
            "due": len(due_now(rows, set(questions))),
            "next_due": min((day.isoformat() for key, day in schedule(rows).items() if key in questions), default=None),
            "subjects": [{"name": SUBJECT_NAMES[subject.subject], "known": subject.known, "answers": subject.answers, "level": subject.level, "measured": subject.measured,
                          "topics": [{"title": lessons[topic.lesson_id]["title"], "known": topic.known, "answers": topic.answers, "level": topic.level}
                                     for topic in sorted(subject.topics, key=lambda topic: topic.known) if topic.lesson_id in lessons]} for subject in subjects],
            "mistakes": [{"question": questions[key]["prompt"], "said": row["given"], "answer": questions[key]["choices"][questions[key]["correct"]],
                          "lesson": lessons[row["lesson_id"]]["title"], "at": row["at"], "unsure": row["doubt"] >= ASK_FROM} for key, row in latest.items() if not row["right"]][::-1],
            "teach_backs": [{"lesson": lessons[row["lesson_id"]]["title"], "result": row["given"], "at": row["at"]} for row in rows[::-1] if row["kind"] == "teach_back" and row["lesson_id"] in lessons],
        }

    @app.get("/api/learners/{learner_id}/answers.csv")
    def answers(learner_id: int) -> Response:
        """Every answer, for a teacher's spreadsheet."""
        if not store.learner(learner_id):
            raise HTTPException(404, "There is no such learner.")
        questions = {question["id"]: question for lesson in lessons.values() for question in lesson["quiz"]}

        def safe(text: object) -> str:
            # A spreadsheet would run a cell that starts like a formula.
            return f"'{text}" if str(text)[:1] in "=+-@\t\r" and str(text) else str(text)

        table = io.StringIO()
        writer = csv.writer(table)
        writer.writerow(["When (UTC)", "Subject", "Lesson", "Kind", "Question", "Answer given", "Right", "Chance it was misheard"])
        for row in store.evidence(learner_id):
            lesson = lessons.get(row["lesson_id"])
            writer.writerow([safe(cell) for cell in (row["at"], SUBJECT_NAMES[lesson["subject"]] if lesson else "", lesson["title"] if lesson else row["lesson_id"], row["kind"].replace("_", " "),
                                                      questions.get(row["question"], {}).get("prompt", ""), row["given"], "yes" if row["right"] else "no", f"{row['doubt']:.0%}")])
        return Response("\ufeff" + table.getvalue(), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": "attachment; filename=voice2learn-answers.csv"})

    @app.get("/api/map")
    def everything(learner: int | None = None) -> list[dict]:
        return topic_map(lessons, store.topics(learner) if learner and store.learner(learner) else {})

    @app.get("/api/lessons")
    def own_lessons() -> list[dict]:
        return own.listed()

    @app.get("/api/lessons/{lesson_id}")
    def own_lesson(lesson_id: str) -> dict:
        if not (found := own.read(lesson_id)):
            raise HTTPException(404, "There is no such lesson.")
        return found

    @app.post("/api/lessons/draft")
    async def draft_lesson(wanted: Draft) -> dict:
        if wanted.subject not in SUBJECT_NAMES:
            raise HTTPException(422, "Choose a subject.")
        try:
            text, doubts = await draft(mind, wanted.title, wanted.text)
        except MindUnavailable:
            raise HTTPException(503, "The language model did not finish. Check that Ollama is running, or try a shorter text.")
        return {"text": text, "doubts": doubts, "exists": id_for(wanted.title) in lessons}

    @app.post("/api/lessons")
    def save_lesson(wanted: Finished) -> dict:
        try:
            lesson = own.save(wanted.subject, wanted.text, wanted.replace)
        except LessonError as error:
            raise HTTPException(422, str(error))
        except FileExistsError:
            raise HTTPException(409, "There is already a lesson with this title.")
        return {"id": lesson["id"], "title": lesson["title"]}

    @app.delete("/api/lessons/{lesson_id}")
    def remove_lesson(lesson_id: str) -> dict:
        if not own.remove(lesson_id):
            raise HTTPException(404, "There is no such lesson.")
        return {"removed": True}

    @app.delete("/api/learners/{learner_id}")
    def remove(learner_id: int) -> dict:
        if not store.remove(learner_id):
            raise HTTPException(404, "There is no such learner.")
        return {"removed": True}

    @app.websocket("/talk")
    async def talk(socket: WebSocket) -> None:
        if socket.headers.get("host") not in HOSTS or socket.headers.get("origin") not in {f"http://{host}" for host in HOSTS}:
            await socket.close(4403)
            return
        await socket.accept()
        chosen = socket.query_params.get("learner", "")
        tutor = Tutor(lessons, store, mind, int(chosen) if chosen.isdigit() else None)
        try:
            await Session(socket, tutor, SpeechDetector(), transcriber, voice).run()
        except (RuntimeError, ConnectionError):
            logger.info("The page was closed")

    @app.get("/progress")
    def progress() -> FileResponse:
        return FileResponse(ROOT / "web" / "progress.html")

    @app.get("/lessons")
    def lesson_maker() -> FileResponse:
        return FileResponse(ROOT / "web" / "lessons.html")

    app.mount("/", StaticFiles(directory=ROOT / "web", html=True))
    return app


def main() -> None:
    import uvicorn

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    print(f"\nVoice2Learn is starting. Open http://localhost:{PORT} in Chrome or Edge.\n")
    uvicorn.run(create_app(), host="127.0.0.1", port=PORT, log_level="warning")


if __name__ == "__main__":
    main()
