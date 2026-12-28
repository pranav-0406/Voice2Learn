"""The Voice2Learn server. Run it with: python -m server.main"""

from __future__ import annotations

import asyncio
import csv
import io
from contextlib import asynccontextmanager
import logging
import os
import secrets
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, WebSocket
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import diary
from .diary import Diary
from .ears import SpeechDetector, Transcriber
from .learner import ENOUGH_FOR_SUBJECT, Store, by_subject, weakest
from .lessons import SUBJECT_NAMES, LessonError, load
from .logins import Logins, TooManyTries
from .maker import LONGEST, OwnLessons, draft, lesson_id as id_for
from .mind import Mind, MindUnavailable
from .revision import due_now, schedule
from .session import Session
from .tutor import GREETING, Tutor, topic_map
from .voice import Voice, VoiceUnavailable

ROOT = Path(__file__).parents[1]
PORT = int(os.environ.get("V2L_PORT", "8420"))
HOSTS = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
logger = logging.getLogger("voice2learn")


class LazyDetector:
    """A keyboard-only connection never needs the speech model or its runtime."""

    def __init__(self):
        self.model = None

    def reset(self):
        if self.model is not None:
            self.model.reset()

    def __call__(self, samples):
        if self.model is None:
            self.model = SpeechDetector()
        return self.model(samples)


class Draft(BaseModel):
    subject: str
    title: str = Field(min_length=3, max_length=80)
    text: str = Field(min_length=200, max_length=LONGEST)


class SignIn(BaseModel):
    name: str = Field(max_length=80)
    pin: str = Field(max_length=20)


class NewLogin(SignIn):
    role: str
    learners: list[int] = []


class LoginChange(BaseModel):
    learners: list[int] | None = None
    pin: str | None = Field(None, max_length=20)


class OwnPin(BaseModel):
    present: str = Field(max_length=20)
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
        await voice.prepare(GREETING)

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
    logins = Logins(store)
    KEY = f"v2l_key_{PORT}"

    def me_of(request: Request) -> dict | None:
        return logins.who(request.cookies.get(KEY))

    def mine(request: Request, learner_id: int) -> dict:
        """The learner, or 404. A learner of somebody else looks the same as one who does not exist."""
        person = store.learner(learner_id)
        if not person or not logins.may_see(me_of(request), learner_id):
            raise HTTPException(404, "There is no such learner.")
        return person

    @app.middleware("http")
    async def only_this_computer(request: Request, call_next):
        """Other websites open in the same browser must not read or change learner records."""
        if request.headers.get("host") not in HOSTS or (request.method != "GET" and request.headers.get("origin") not in {f"http://{host}" for host in HOSTS}):
            return JSONResponse({"detail": "Open this app on its own address."}, 403)
        path, me = request.url.path, me_of(request)
        if logins.any() and not me and path.startswith(("/api/learners", "/api/lessons", "/api/logins")):
            return JSONResponse({"detail": "Sign in on the Progress page first."}, 401)
        if path.startswith("/api/lessons") and not logins.may_make_lessons(me):
            return JSONResponse({"detail": "Only teachers can make lessons."}, 403)
        if path.startswith("/api/logins") and not logins.may_manage(me):
            return JSONResponse({"detail": "Only the person in charge can change logins."}, 403)
        reply = await call_next(request)
        reply.headers["Content-Security-Policy"] = "default-src 'self'; connect-src 'self' ws://127.0.0.1:* ws://localhost:*; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'"
        reply.headers["X-Content-Type-Options"] = "nosniff"
        reply.headers["Cache-Control"] = "no-cache"
        return reply

    @app.get("/api/ready")
    async def readiness() -> dict:
        return ready

    def signed_in(key: str) -> JSONResponse:
        reply = JSONResponse({"signed_in": True})
        reply.set_cookie(KEY, key, httponly=True, samesite="strict")
        return reply

    def allowed(change):
        try:
            return change()
        except ValueError as error:
            raise HTTPException(422, str(error))

    @app.get("/api/me")
    def whoami(request: Request) -> dict:
        me = me_of(request)
        return {"names": logins.names(), "me": me, "may_make_lessons": logins.may_make_lessons(me), "may_manage": logins.may_manage(me)}

    @app.post("/api/sign-in")
    def sign_in(wanted: SignIn) -> JSONResponse:
        try:
            key = logins.sign_in(wanted.name, wanted.pin)
        except TooManyTries as error:
            raise HTTPException(429, f"Too many wrong tries. Try again in {error.wait} seconds.")
        if not key:
            raise HTTPException(403, "That PIN is not right.")
        return signed_in(key)

    @app.post("/api/sign-out")
    def sign_out(request: Request) -> dict:
        logins.sign_out(request.cookies.get(KEY))
        return {"signed_in": False}

    @app.post("/api/me/pin")
    def own_pin(wanted: OwnPin, request: Request) -> JSONResponse:
        me = me_of(request)
        if not me:
            raise HTTPException(401, "Sign in first.")
        try:
            if not logins.sign_in(me["name"], wanted.present):
                raise HTTPException(403, "The present PIN is not right.")
        except TooManyTries as error:
            raise HTTPException(429, f"Too many wrong tries. Try again in {error.wait} seconds.")
        allowed(lambda: logins.set_pin(me["id"], wanted.pin))
        return signed_in(logins.sign_in(me["name"], wanted.pin))

    @app.get("/api/logins")
    def all_logins() -> list[dict]:
        return logins.everyone()

    @app.post("/api/logins")
    def add_login(wanted: NewLogin) -> Response:
        first = not logins.any()
        login_id = allowed(lambda: logins.add(wanted.name, wanted.role, wanted.pin, wanted.learners))
        return signed_in(logins.sign_in(wanted.name, wanted.pin)) if first else JSONResponse({"id": login_id})

    @app.put("/api/logins/{login_id}")
    def change_login(login_id: int, wanted: LoginChange) -> dict:
        if not logins.person(login_id):
            raise HTTPException(404, "There is no such login.")
        if wanted.pin is not None:
            allowed(lambda: logins.set_pin(login_id, wanted.pin))
        if wanted.learners is not None:
            logins.choose_learners(login_id, wanted.learners)
        return {"saved": True}

    @app.delete("/api/logins/{login_id}")
    def remove_login(login_id: int) -> dict:
        allowed(lambda: logins.remove(login_id))
        return {"removed": True}

    @app.get("/api/learners")
    def learners(request: Request) -> list[dict]:
        me = me_of(request)
        return [person for person in store.learners() if logins.may_see(me, person["id"])]

    @app.get("/api/learners/{learner_id}")
    def report(learner_id: int, request: Request) -> dict:
        person = mine(request, learner_id)
        subjects = by_subject(store.topics(learner_id), lessons)
        weak = weakest(subjects)
        questions = {question["id"]: question for lesson in lessons.values() for question in lesson["quiz"]}
        rows = store.evidence(learner_id)
        latest: dict[str, dict] = {row["question"]: row for row in rows if row["question"] in questions}
        return {
            "learner": person,
            "may_delete": logins.may_delete(me_of(request), learner_id),
            "weakest": SUBJECT_NAMES[weak.subject] if weak else None,
            "enough": ENOUGH_FOR_SUBJECT,
            "due": len(due_now(rows, set(questions))),
            "next_due": min((day.isoformat() for key, day in schedule(rows).items() if key in questions), default=None),
            "subjects": [{"name": SUBJECT_NAMES[subject.subject], "known": subject.known, "answers": subject.answers, "level": subject.level,
                          "topics": [{"title": lessons[topic.lesson_id]["title"], "known": topic.known, "answers": topic.answers, "level": topic.level}
                                     for topic in sorted(subject.topics, key=lambda topic: topic.known) if topic.lesson_id in lessons]} for subject in subjects],
            "mistakes": [{"question": questions[key]["prompt"], "said": row["given"], "answer": questions[key]["choices"][questions[key]["correct"]],
                          "lesson": lessons[row["lesson_id"]]["title"], "at": row["at"]} for key, row in latest.items() if not row["right"]][::-1],
            "teach_backs": [{"lesson": lessons[row["lesson_id"]]["title"], "result": row["given"], "at": row["at"]} for row in rows[::-1] if row["kind"] == "teach_back" and row["lesson_id"] in lessons],
        }

    @app.get("/api/learners/{learner_id}/answers.csv")
    def answers(learner_id: int, request: Request) -> Response:
        """Every answer, for a teacher's spreadsheet."""
        mine(request, learner_id)
        questions = {question["id"]: question for lesson in lessons.values() for question in lesson["quiz"]}

        def safe(text: object) -> str:
            # A spreadsheet would run a cell that starts like a formula.
            return f"'{text}" if str(text)[:1] in "=+-@\t\r" and str(text) else str(text)

        table = io.StringIO()
        writer = csv.writer(table)
        writer.writerow(["When (UTC)", "Subject", "Lesson", "Kind", "Question", "Answer given", "Right"])
        for row in store.evidence(learner_id):
            lesson = lessons.get(row["lesson_id"])
            writer.writerow([safe(cell) for cell in (row["at"], SUBJECT_NAMES[lesson["subject"]] if lesson else "", lesson["title"] if lesson else row["lesson_id"], row["kind"].replace("_", " "),
                                                      questions.get(row["question"], {}).get("prompt", ""), row["given"], "yes" if row["right"] else "no")])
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
    def remove(learner_id: int, request: Request) -> dict:
        mine(request, learner_id)
        if not logins.may_delete(me_of(request), learner_id):
            raise HTTPException(403, "A teacher cannot delete a learner. Ask a parent or the person in charge.")
        store.remove(learner_id)
        return {"removed": True}

    # A one-use reconnect token belongs to this tab only. It travels as a
    # subprotocol, never in the URL or access log. Retain no microphone buffers.
    interrupted: dict[str, Tutor] = {}

    @app.websocket("/talk")
    async def talk(socket: WebSocket) -> None:
        if socket.headers.get("host") not in HOSTS or socket.headers.get("origin") not in {f"http://{host}" for host in HOSTS}:
            await socket.close(4403)
            return
        protocols = socket.scope.get("subprotocols", [])
        await socket.accept(subprotocol="v2l" if "v2l" in protocols else None)
        key = next((value for value in protocols if value.startswith("resume.")), "")
        tutor = interrupted.pop(key, None)
        if tutor and (not tutor.store.learner(tutor.learner_id) or
                      any(q not in lessons.get(q["id"].split("/")[0], {}).get("quiz", []) for q in tutor.questions)):
            tutor = None
        if not tutor:
            chosen = socket.query_params.get("learner", "")
            tutor = Tutor(lessons, store, mind, int(chosen) if chosen.isdecimal() and len(chosen) <= 16 else None)
        token = "resume." + secrets.token_urlsafe(24)
        recorded = Diary(socket, diary.wanted() == "sound") if diary.wanted() else None
        try:
            if "v2l" in protocols:
                await socket.send_json({"type": "resume", "token": token})
            await Session(recorded or socket, tutor, LazyDetector(), transcriber, voice).run()
        except (RuntimeError, ConnectionError):
            logger.info("The page was closed")
        finally:
            if recorded:
                recorded.write()
            if "v2l" in protocols and tutor.mode == "quiz":
                tutor.confirming = False
                tutor.history.clear()
                tutor.last.clear()
                if len(interrupted) >= 32:
                    interrupted.pop(next(iter(interrupted)))
                interrupted[token] = tutor
                asyncio.get_running_loop().call_later(90, interrupted.pop, token, None)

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
