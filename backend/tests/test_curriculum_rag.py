"""Curriculum retrieval, source attribution, scope, follow-ups and command separation."""

from __future__ import annotations

from pathlib import Path
import pytest
from starlette.testclient import TestClient

from app.core.config import get_settings
from app.db.database import Database
from app.main import app
from app.qa.assistant import (
    CLARIFICATION_PROMPT,
    CurriculumAssistant,
    is_anaphoric_follow_up,
    resolve_follow_up_query,
)
from app.qa.retriever import CurriculumRetriever, tokenize_query

pytestmark = pytest.mark.usefixtures("signed_in")


@pytest.fixture
def test_db(tmp_path: Path) -> Database:
    """Initialize a test database with curriculum tables seeded."""
    db_path = tmp_path / "rag_test.sqlite3"
    db = Database(db_path)
    db.initialize()
    return db


@pytest.fixture
def retriever(test_db: Database) -> CurriculumRetriever:
    return CurriculumRetriever(test_db)


@pytest.fixture
def assistant(retriever: CurriculumRetriever) -> CurriculumAssistant:
    return CurriculumAssistant(retriever)


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("VOICE2LEARN_DATABASE_PATH", str(tmp_path / "rag_api.sqlite3"))
    get_settings.cache_clear()
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    get_settings.cache_clear()


# ─── 1. Tokenization & Helper Tests ──────────────────────────────────────────

def test_tokenize_query_removes_stop_words() -> None:
    tokens = tokenize_query("What is the state of matter?")
    assert "state" in tokens
    assert "matter" in tokens
    assert "what" not in tokens
    assert "is" not in tokens
    assert "the" not in tokens
    assert "of" not in tokens


def test_tokenize_query_handles_all_stop_words_fallback() -> None:
    tokens = tokenize_query("what is it")
    assert tokens == ["what", "is", "it"]


# ─── 2. Curriculum Retrieval & Relevance Ranking ──────────────────────────────

def test_retriever_finds_matter_concept(retriever: CurriculumRetriever) -> None:
    docs = retriever.retrieve("What is matter?")
    assert len(docs) > 0
    top = docs[0]
    assert top.is_supported
    assert "matter" in top.summary.lower() or "matter" in (top.concept_title or "").lower()
    assert top.subject_id == "science"


def test_retriever_finds_sea_turtles(retriever: CurriculumRetriever) -> None:
    docs = retriever.retrieve("Tell me about sea turtles")
    assert len(docs) > 0
    top = docs[0]
    assert top.is_supported
    assert "turtle" in (top.concept_title or "").lower() or "turtle" in top.summary.lower()
    assert top.subject_id == "english"


def test_retriever_finds_measurements(retriever: CurriculumRetriever) -> None:
    docs = retriever.retrieve("What is an SI unit of length?")
    assert len(docs) > 0
    top = docs[0]
    assert top.is_supported
    assert top.subject_id == "science"
    assert "measurement" in top.chapter_title.lower() or "measurements" in (top.concept_title or "").lower()


# ─── 3. Subject Filters & Inferred Filters ─────────────────────────────────────

def test_retriever_explicit_subject_filter(retriever: CurriculumRetriever) -> None:
    docs = retriever.retrieve("units", subject_id="science")
    for doc in docs:
        assert doc.subject_id == "science"


def test_retriever_infers_subject_from_query(retriever: CurriculumRetriever) -> None:
    docs = retriever.retrieve("What do we learn in science about matter?")
    assert len(docs) > 0
    assert docs[0].subject_id == "science"


def test_retriever_infers_mathematics_from_query(retriever: CurriculumRetriever) -> None:
    docs = retriever.retrieve("What are patterns in math?")
    assert len(docs) > 0
    assert docs[0].is_supported
    assert {doc.subject_id for doc in docs} == {"mathematics"}
    # No lesson explains fractions, so naming the subject must not produce an answer.
    assert not any(doc.is_supported for doc in retriever.retrieve("What are fractions in math?"))


# ─── 4. Active Screen Context Boosts ──────────────────────────────────────────

def test_retriever_context_boosts_matching_concept(retriever: CurriculumRetriever) -> None:
    context = {"screen": "/concept/sci-ch01-c01", "concept_id": "sci-ch01-c01"}
    docs = retriever.retrieve("measurements", context=context)
    assert len(docs) > 0
    # The active concept gets a relevance boost
    assert docs[0].concept_id == "sci-ch01-c01"


# ─── 5. Anti-Hallucination & Out-of-Scope Rejection ───────────────────────────

def test_retriever_rejects_completely_unsupported_topic(retriever: CurriculumRetriever) -> None:
    docs = retriever.retrieve("Who won the 2026 World Cup in football?")
    if docs:
        assert not docs[0].is_supported


def test_assistant_returns_out_of_scope_for_unrelated_topic(assistant: CurriculumAssistant) -> None:
    result = assistant.answer_question("What is cryptocurrency and Bitcoin?")
    assert not result.supported
    assert result.source is None
    assert "outside our Class 6 curriculum" in result.answer


def test_assistant_rejects_random_single_keyword_hit(assistant: CurriculumAssistant) -> None:
    """A single incidental keyword match without topical coverage must be rejected."""
    result = assistant.answer_question("Where can I buy a quantum computer in Tokyo?")
    assert not result.supported
    assert "outside our Class 6 curriculum" in result.answer


# ─── 6. Direct Summary Fallback (Offline Mode) ────────────────────────────────

def test_assistant_direct_summary(assistant: CurriculumAssistant) -> None:
    result = assistant.answer_question(
        "What are the three states of matter?",
        context={"screen": "/lesson/science-matter-basics"},
    )
    assert result.supported
    assert result.source is not None
    assert result.source.subject_id == "science"
    assert "matter" in result.answer.lower() or "solid" in result.answer.lower()


def test_assistant_extracts_relevant_key_point(assistant: CurriculumAssistant) -> None:
    result = assistant.answer_question(
        "Which sea turtle is the largest?",
    )
    assert result.supported
    assert result.source is not None
    assert "Leatherback" in result.answer or "turtle" in result.answer.lower()



def test_detects_anaphoric_follow_up() -> None:
    assert is_anaphoric_follow_up("What is its state?")
    assert is_anaphoric_follow_up("Why does it do that?")
    assert is_anaphoric_follow_up("Explain this please")
    assert not is_anaphoric_follow_up("What are the characteristics of living organisms?")


def test_resolves_follow_up_with_active_context() -> None:
    context = {"lesson_topic": "States of Matter"}
    resolved = resolve_follow_up_query("What is its shape?", context)
    assert "States of Matter" in resolved


def test_vague_question_without_context_asks_clarification(assistant: CurriculumAssistant) -> None:
    result = assistant.answer_question("what is it")
    assert not result.supported
    assert result.clarification == CLARIFICATION_PROMPT


# ─── 10. Command Separation Integrity ─────────────────────────────────────────

def test_questions_never_produce_commands(assistant: CurriculumAssistant) -> None:
    result = assistant.answer_question("What is matter?")
    # Assert assistant answer has no command attribute or execution hook
    assert not hasattr(result, "command") or getattr(result, "command") is None


# ─── 11. REST API /api/curriculum/ask Endpoint ────────────────────────────────

def test_curriculum_ask_endpoint_valid_question(client: TestClient) -> None:
    response = client.post(
        "/api/curriculum/ask",
        json={"question": "What is matter?", "context": {"screen": "/lesson/science-matter-basics"}},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["question"] == "What is matter?"
    assert data["supported"] is True
    assert "matter" in data["answer"].lower() or "mass" in data["answer"].lower()
    assert data["source"] is not None
    assert data["source"]["subject_id"] == "science"
    assert data["source"]["chapter_title"] is not None


def test_curriculum_ask_endpoint_out_of_scope(client: TestClient) -> None:
    response = client.post(
        "/api/curriculum/ask",
        json={"question": "How do I trade cryptocurrencies on the stock market?"},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["supported"] is False
    assert "outside our Class 6 curriculum" in data["answer"]
    assert data["source"] is None


def test_curriculum_ask_endpoint_subject_filter(client: TestClient) -> None:
    response = client.post(
        "/api/curriculum/ask",
        json={"question": "Tell me about sea turtles", "subject_id": "english"},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["supported"] is True
    assert data["source"]["subject_id"] == "english"
