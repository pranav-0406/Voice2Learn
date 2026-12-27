"""Tests for the Voice2Learn AI Browser Agent Runtime and Action Engine (Phase 2)."""

import pytest
from fastapi.testclient import TestClient

from app.agent.runtime import AgentRuntime
from app.agent.schemas import (
    ActionType,
    AgentContext,
    AgentRunRequest,
)
from app.core.config import get_settings
from app.curriculum.resolver import CurriculumResolver
from app.db.database import Database
from app.main import app

pytestmark = pytest.mark.usefixtures("signed_in")


@pytest.fixture
def agent_setup(tmp_path, monkeypatch):
    database_path = tmp_path / "voice2learn-agent-test.sqlite3"
    monkeypatch.setenv("VOICE2LEARN_DATABASE_PATH", str(database_path))
    get_settings.cache_clear()
    with TestClient(app) as test_client:
        db = Database(database_path)
        resolver = CurriculumResolver(db)
        runtime = AgentRuntime(database=db, resolver=resolver)
        yield test_client, db, resolver, runtime
    get_settings.cache_clear()


# =====================================================================
# Curriculum resolution
# =====================================================================

def test_agent_runtime_curriculum_resolution(agent_setup) -> None:
    _, _, _, runtime = agent_setup

    # Science Unit 2 resolution
    res = runtime.execute_curriculum_resolution({"subject": "science", "unit_number": 2})
    assert res["found"] is True
    assert res["subject_id"] == "science"
    assert res["chapter_number"] == 2
    assert "Force and Motion" in res["chapter_title"]
    assert res["target_url"] == "/concept/sci-ch02-c01"

    # Invalid unit resolution
    res_invalid = runtime.execute_curriculum_resolution({"subject": "science", "unit_number": 99})
    assert res_invalid["found"] is False
    assert "Science has 7 units" in res_invalid["error"]


# =====================================================================
# 3. Deterministic Fallback Execution
# =====================================================================

def test_agent_runtime_fallback_science_unit_2(agent_setup) -> None:
    _, _, _, runtime = agent_setup

    req = AgentRunRequest(
        prompt="Go to Science Unit 2 and start where I left off",
        context=AgentContext(current_url="/dashboard", page_title="Dashboard"),
    )

    resp = runtime._fallback_rule_execution("test_run_1", req)
    assert resp.status == "completed"
    assert resp.target_url == "/concept/sci-ch02-c01"
    assert len(resp.steps) >= 2
    assert resp.steps[0].action.action_type == ActionType.NAVIGATE
    assert resp.steps[1].action.action_type == ActionType.COMPLETE_TASK


def test_agent_runtime_fallback_nonexistent_unit(agent_setup) -> None:
    _, _, _, runtime = agent_setup

    req = AgentRunRequest(
        prompt="Open Science Unit 99",
        context=AgentContext(current_url="/dashboard", page_title="Dashboard"),
    )

    resp = runtime._fallback_rule_execution("test_run_2", req)
    assert resp.status == "needs_clarification"
    assert "Science has 7 units" in resp.final_message


def test_agent_runtime_fallback_quiz(agent_setup) -> None:
    _, _, _, runtime = agent_setup

    req = AgentRunRequest(
        prompt="Take me to the adaptive quiz",
        context=AgentContext(current_url="/dashboard"),
    )

    resp = runtime._fallback_rule_execution("test_run_3", req)
    assert resp.status == "completed"
    assert resp.target_url == "/quiz"


# =====================================================================
def test_api_agent_run_endpoint(agent_setup) -> None:
    client, _, _, _ = agent_setup

    response = client.post(
        "/api/agent/run",
        json={
            "prompt": "Go to Science Unit 2 and start where I left off",
            "context": {
                "learner_id": "test-learner",
                "current_url": "/dashboard",
                "page_title": "Dashboard",
            },
        },
    )

    assert response.status_code == 200
    data = response.json()
    assert data["status"] in {"completed", "needs_clarification"}
    assert data["target_url"] == "/concept/sci-ch02-c01"
    assert data["total_steps"] >= 1
    assert "run_id" in data
