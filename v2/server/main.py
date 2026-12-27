"""The Voice2Learn server. Run it with: python -m server.main"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import logging
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, WebSocket
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .ears import SpeechDetector, Transcriber
from .learner import ENOUGH_FOR_SUBJECT, Store, by_subject, weakest
from .lessons import SUBJECT_NAMES, load
from .mind import Mind, MindUnavailable
from .session import Session
from .tutor import Tutor
from .voice import Voice, VoiceUnavailable

ROOT = Path(__file__).parents[1]
PORT = int(os.environ.get("V2L_PORT", "8420"))
HOSTS = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
logger = logging.getLogger("voice2learn")


def create_app(database: Path | str | None = None, mind: Mind | None = None, warm: bool = True) -> FastAPI:
    lessons = load()
    store = Store(database or os.environ.get("V2L_DATABASE") or ROOT / "data" / "learners.db")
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

    @app.middleware("http")
    async def only_this_computer(request: Request, call_next):
        """Other websites open in the same browser must not read or change learner records."""
        if request.headers.get("host") not in HOSTS or (request.method != "GET" and request.headers.get("origin") not in {f"http://{host}" for host in HOSTS}):
            return JSONResponse({"detail": "Open this app on its own address."}, 403)
        reply = await call_next(request)
        reply.headers["Content-Security-Policy"] = "default-src 'self'; connect-src 'self' ws://127.0.0.1:* ws://localhost:*; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'"
        reply.headers["X-Content-Type-Options"] = "nosniff"
        reply.headers["Cache-Control"] = "no-cache"
        return reply

    @app.get("/api/ready")
    async def readiness() -> dict:
        return ready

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
            "subjects": [{"name": SUBJECT_NAMES[subject.subject], "known": subject.known, "answers": subject.answers, "level": subject.level,
                          "topics": [{"title": lessons[topic.lesson_id]["title"], "known": topic.known, "answers": topic.answers, "level": topic.level}
                                     for topic in sorted(subject.topics, key=lambda topic: topic.known) if topic.lesson_id in lessons]} for subject in subjects],
            "mistakes": [{"question": questions[key]["prompt"], "said": row["given"], "answer": questions[key]["choices"][questions[key]["correct"]],
                          "lesson": lessons[row["lesson_id"]]["title"], "at": row["at"]} for key, row in latest.items() if not row["right"]][::-1],
            "teach_backs": [{"lesson": lessons[row["lesson_id"]]["title"], "result": row["given"], "at": row["at"]} for row in rows[::-1] if row["kind"] == "teach_back" and row["lesson_id"] in lessons],
        }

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
