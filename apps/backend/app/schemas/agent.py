"""Work handed to the user's agent, as the app reports it."""

from typing import Any, Literal

from pydantic import BaseModel

AgentTaskName = Literal[
    "review_master_cv",
    "ask_questions",
    "prepare_application",
    "write_answers",
    "review_rejection",
]


class AgentRun(BaseModel):
    """A task handed to the user's agent, as the app reports it."""

    run_id: str
    task: AgentTaskName
    #: What the task is about, for a task about one thing: an application's id,
    #: or for the answers the resume's id ("reusable" for the reusable list).
    subject_id: str | None = None
    #: queued: waiting for an agent. running: an agent has it.
    status: Literal["queued", "running", "done", "failed"]
    #: Who has it: an agent session the user has open, or one the app started.
    worker: Literal["session", "app"] | None = None
    created_at: str
    started_at: str | None = None
    finished_at: str | None = None
    #: What the agent said it did, for the user to read.
    summary: str | None = None
    #: Why a failed task failed, in words for the user.
    error: str | None = None
    #: What a run the app started cost, in the CLI's own estimate.
    cost_usd: float | None = None


def run_of(task: dict[str, Any] | None) -> AgentRun | None:
    """A row of the queue as the app reports it."""
    if task is None:
        return None
    return AgentRun(
        run_id=task["task_id"],
        task=task["kind"],
        subject_id=task.get("subject_id"),
        status=task["status"],
        worker=task["worker"],
        created_at=task["created_at"],
        started_at=task["started_at"],
        finished_at=task["finished_at"],
        summary=task["summary"],
        error=task["error"],
        cost_usd=task["cost_usd"],
    )
