"""Work the app hands to the user's agent: who is there to take it, and how it went."""

import logging

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.database import db
from app.routers.config import _load_config, _save_config
from app.schemas.agent import AgentRun, AgentTaskName, run_of
from app.schemas.profile import MAX_WAITING_QUESTIONS
from app.services import agent_runner, agent_tasks

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/agent", tags=["Agent"])

#: Config key: may the app start an agent itself when no session is open.
AUTO_START_KEY = "agent_auto_start"


class AgentState(BaseModel):
    """Who can take work for the agent right now, and the last task."""

    #: True when an agent session with the skill is waiting for work.
    listening: bool = False
    #: True when the app can start Claude Code itself on this machine.
    available: bool = False
    #: True when the app may do that on its own when no session is open.
    auto_start: bool = True
    #: The last read of the master CV handed over.
    run: AgentRun | None = None
    #: The last round of questions the user asked for.
    asking: AgentRun | None = None


class AgentSettings(BaseModel):
    auto_start: bool


class AgentRunRequest(BaseModel):
    task: AgentTaskName = "review_master_cv"
    #: The application to prepare, or the rejected one to review.
    application_id: str | None = None
    #: For the answers: the resume of the application they are for. Without it
    #: the reusable answers are written.
    resume_id: str | None = None


def _agent_mode() -> bool:
    from app.routers.applications import _agent_mode as agent_mode

    return agent_mode()


def auto_start_enabled() -> bool:
    """On unless the user switched it off."""
    return bool(_load_config().get(AUTO_START_KEY, True))


def can_start() -> bool:
    """True when an agent the app starts would work: agent mode, and Claude Code here."""
    return _agent_mode() and agent_runner.available()


async def _state() -> AgentState:
    return AgentState(
        listening=agent_tasks.listening(),
        available=can_start(),
        auto_start=auto_start_enabled(),
        run=run_of(await agent_tasks.current("review_master_cv")),
        asking=run_of(await agent_tasks.current("ask_questions")),
    )


@router.get("", response_model=AgentState)
async def get_agent_state() -> AgentState:
    """Whether an agent is there to take work, and the last task handed over."""
    return await _state()


@router.put("", response_model=AgentState)
async def update_agent_settings(request: AgentSettings) -> AgentState:
    """Let the app start an agent itself when no session is open, or not."""
    stored = _load_config()
    stored[AUTO_START_KEY] = request.auto_start
    _save_config(stored)
    return await _state()


@router.post("/runs", response_model=AgentState)
async def start_agent_run(request: AgentRunRequest) -> AgentState:
    """Hand a task to the agent because the user asked for it now: a read of the
    master CV, a round of questions about what it still lacks for a resume, one
    application (the posting read, and its documents written), the answers to
    recruiter questions that are still empty, or the review of a rejection.

    An open agent session takes it if one is listening. Otherwise the app starts
    its own agent where it can, whatever the automatic setting says, because this
    is an explicit request. Otherwise the task waits in the queue.
    """
    if not _agent_mode():
        raise HTTPException(
            status_code=409, detail="This needs agent mode. Switch it on in Settings."
        )
    if await db.get_master_resume() is None:
        raise HTTPException(status_code=400, detail="Upload your master CV first.")
    if request.task == "ask_questions":
        waiting = await agent_tasks.waiting_questions()
        if waiting >= MAX_WAITING_QUESTIONS:
            # A round would have no room to ask anything.
            raise HTTPException(
                status_code=409,
                detail=(
                    f"{waiting} questions are still waiting for you. "
                    "Answer or skip them, then ask for more."
                ),
            )
    subject_id: str | None = None
    if request.task in ("prepare_application", "review_rejection"):
        subject_id = request.application_id
        application = await db.get_application(subject_id) if subject_id else None
        if application is None:
            raise HTTPException(status_code=404, detail="Application not found")
        if request.task == "review_rejection" and application["status"] != "rejected":
            raise HTTPException(
                status_code=409, detail="Only a rejected application can be reviewed."
            )
    if request.task == "write_answers":
        if request.resume_id and await db.get_resume(request.resume_id) is None:
            raise HTTPException(status_code=404, detail="Resume not found")
        subject_id = request.resume_id or agent_runner.REUSABLE_ANSWERS
    await agent_tasks.submit(
        request.task, app_may_start=can_start(), subject_id=subject_id
    )
    return await _state()
