"""FastAPI router for the AI Browser Agent runtime."""

import logging

from fastapi import APIRouter, Depends, status

from app.agent.runtime import AgentRuntime
from app.agent.schemas import AgentRunRequest, AgentRunResponse
from app.api.dependencies import get_agent_runtime, get_current_student

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/agent", tags=["agent"])


@router.post("/run", response_model=AgentRunResponse, status_code=status.HTTP_200_OK)
def run_browser_agent(
    payload: AgentRunRequest,
    student: dict = Depends(get_current_student),
    agent_runtime: AgentRuntime = Depends(get_agent_runtime),
) -> AgentRunResponse:
    """Execute the AI Browser Agent loop for a student natural language prompt."""
    # The agent reads the learner's saved position, so the token decides whose.
    payload.context.learner_id = student["id"]
    response = agent_runtime.run(payload)
    logger.info("agent_finished status=%s navigates=%s", response.status, bool(response.target_url))
    return response
