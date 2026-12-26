"""Reusable FastAPI dependencies."""

from functools import lru_cache
from pathlib import Path

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import get_settings
from app.core.security import decode_access_token, pin_version
from app.db.database import Database
from app.voice.meaning import Topic

security_bearer = HTTPBearer(auto_error=False)


def get_database() -> Database:
    return Database(get_settings().database_path)


def get_current_student(
    auth: HTTPAuthorizationCredentials | None = Depends(security_bearer),
    database: Database = Depends(get_database),
) -> dict:
    if not auth or not auth.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing authentication credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
    payload = decode_access_token(auth.credentials)
    if not payload or "sub" not in payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    student = database.get_student_by_id(payload["sub"])
    if not student or payload.get("pv") != pin_version(str(student["pin_hash"])):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Please sign in again",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return student


def require_own_record(learner_id: object, student: dict) -> str:
    """Return the learner id if it belongs to the signed-in student.

    The answer is the same whether or not another learner exists.
    """
    if str(learner_id) != student["id"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only use your own learner profile",
        )
    return student["id"]


def get_curriculum_retriever(database: Database = Depends(get_database)):
    from app.qa.retriever import CurriculumRetriever
    return CurriculumRetriever(database)


def get_curriculum_assistant(
    retriever=Depends(get_curriculum_retriever),
):
    from app.qa.assistant import CurriculumAssistant
    return CurriculumAssistant(retriever)


@lru_cache(maxsize=4)
def _topics_in(database_path: Path) -> tuple[Topic, ...]:
    from app.curriculum.topics import curriculum_topics

    return curriculum_topics(Database(database_path))


def get_topics() -> tuple[Topic, ...]:
    """The chapters and their words. They do not change while the server runs."""
    return _topics_in(get_settings().database_path)


def get_curriculum_resolver(database: Database = Depends(get_database)):
    from app.curriculum.resolver import CurriculumResolver
    return CurriculumResolver(database)


def get_agent_runtime(
    database: Database = Depends(get_database),
    resolver=Depends(get_curriculum_resolver),
    settings=Depends(get_settings),
):
    from app.agent.runtime import AgentRuntime
    return AgentRuntime(database=database, resolver=resolver, settings=settings, topics=get_topics())

