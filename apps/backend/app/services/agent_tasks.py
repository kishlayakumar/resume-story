"""Work the app hands to the user's agent: a queue on disk, and who takes from it.

The interface is a connector to the agent. When something needs the agent (a
master CV was just uploaded, a job posting was just saved), the app writes a
task to the ``agent_tasks`` table and whoever is there does it:

* **An agent session the user has open, with the skill loaded.** It waits with
  ``wait_for_task``; while it waits it marks itself as listening, so the app
  knows a task will be taken. Any agent can do this, not only Claude Code.
* **A Claude Code the app starts itself** (``agent_runner``), when no session
  is listening, Claude Code is installed and the user has not switched that off.
* **Nobody yet.** The task stays queued. The next session that loads the skill
  asks for waiting work first, so nothing handed over is lost.
"""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from app.config import settings
from app.database import db
from app.services import agent_runner
from app.services.agent_runner import MAX_SUMMARY_CHARACTERS

logger = logging.getLogger(__name__)

TaskKind = Literal[
    "review_master_cv",
    "ask_questions",
    "prepare_application",
    "write_answers",
    "review_rejection",
]
KINDS: tuple[str, ...] = (
    "review_master_cv",
    "ask_questions",
    "prepare_application",
    "write_answers",
    "review_rejection",
)
#: Tasks made from what is already there. They ask the user nothing.
_NEVER_ASKS: frozenset[str] = frozenset(
    {"prepare_application", "write_answers", "review_rejection"}
)

#: An agent session the user has open.
SESSION = "session"
#: An agent the app started itself.
APP = "app"

#: Touched by a waiting session; its age says whether one is still there.
LISTENER_FILE = ".agent-listening"
#: How often a waiting session looks for work and says it is still there.
POLL_SECONDS = 1.0
#: A listener heard from within this long is taken to be waiting.
LISTENER_FRESH_SECONDS = 8.0
#: How long a listening session gets to take a task before the app steps in.
PICKUP_GRACE_SECONDS = 20.0
#: A session that took a task and has not reported back in this long is gone.
SESSION_STALE_SECONDS = 45 * 60.0

# Runs and timers of this process. A "running" task of the app that is not here
# belongs to a process that has ended.
_app_runs: dict[str, asyncio.Task[None]] = {}
_timers: set[asyncio.Task[None]] = set()


def _listener_path() -> Path:
    return settings.data_dir / LISTENER_FILE


def mark_listening() -> None:
    """Say that an agent session is waiting for work right now."""
    path = _listener_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch()


def stop_listening() -> None:
    _listener_path().unlink(missing_ok=True)


def listening() -> bool:
    """True when an agent session said it was waiting within the last few seconds."""
    try:
        return time.time() - _listener_path().stat().st_mtime < LISTENER_FRESH_SECONDS
    except OSError:
        return False


def _age_seconds(moment: str | None) -> float:
    if not moment:
        return 0.0
    try:
        then = datetime.fromisoformat(moment)
    except ValueError:
        return 0.0
    if then.tzinfo is None:
        then = then.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - then).total_seconds()


async def questions_wanted() -> bool:
    """True only before the agent has ever asked the user anything.

    The read of a master CV asks a few questions once. Every later read brings
    the copy up to date and asks nothing: a user who answers and is asked again,
    and again, stops answering.
    """
    return not any(
        question["source"] == "agent" for question in await db.list_profile_questions()
    )


async def _may_ask(kind: TaskKind) -> bool:
    """A round the user asked for always may ask; a read asks only the first time.

    An application, its answers and a rejection review are made from what the
    master CV says: they ask nothing.
    """
    if kind in _NEVER_ASKS:
        return False
    return kind == "ask_questions" or await questions_wanted()


async def waiting_questions() -> int:
    """How many of the agent's questions still wait for the user's answer."""
    return sum(
        1
        for question in await db.list_profile_questions()
        if question["source"] == "agent"
        and question["status"] == "open"
        and not question["job_id"]
    )


async def _app_run(task_id: str, kind: TaskKind, subject_id: str | None) -> None:
    try:
        summary, error, cost = await agent_runner.run(
            kind, ask_questions=await _may_ask(kind), subject_id=subject_id
        )
    except asyncio.CancelledError:
        await db.finish_agent_task(task_id, summary=None, error="The run was stopped.")
        raise
    await db.finish_agent_task(task_id, summary=summary, error=error, cost_usd=cost)
    logger.info("Agent task %s finished: %s", task_id, "failed" if error else "done")


async def start_app_run(task_id: str) -> bool:
    """Have a Claude Code the app starts do a queued task. False if it was taken."""
    claimed = await db.claim_agent_task(task_id, APP)
    if claimed is None:
        return False
    background = asyncio.create_task(
        _app_run(task_id, claimed["kind"], claimed["subject_id"])
    )
    _app_runs[task_id] = background
    background.add_done_callback(lambda _done: _app_runs.pop(task_id, None))
    return True


async def _step_in_if_not_taken(task_id: str) -> None:
    """A session said it was listening. If it has not taken the task, the app does."""
    await asyncio.sleep(PICKUP_GRACE_SECONDS)
    task = await db.get_agent_task(task_id)
    if task and task["status"] == "queued" and agent_runner.available():
        await start_app_run(task_id)


async def current(
    kind: TaskKind, subject_id: str | None = None
) -> dict[str, Any] | None:
    """The newest task of ``kind``, with a task nobody is doing any more closed.

    ``subject_id`` narrows it to the tasks about one thing (an application).
    Called by the app's server only: it knows which runs it started itself.
    """
    task = await db.latest_agent_task(kind, subject_id)
    if task is None or task["status"] != "running":
        return task
    reason: str | None = None
    if task["worker"] == APP and task["task_id"] not in _app_runs:
        reason = "The app was restarted before the agent finished. Start it again."
    elif (
        task["worker"] == SESSION
        and _age_seconds(task["started_at"]) > SESSION_STALE_SECONDS
    ):
        reason = "Your agent took this and did not report back. Start it again."
    if reason is None:
        return task
    return (
        await db.finish_agent_task(task["task_id"], summary=None, error=reason) or task
    )


async def submit(
    kind: TaskKind, *, app_may_start: bool, subject_id: str | None = None
) -> dict[str, Any]:
    """Hand ``kind`` to the user's agent, and return the task.

    One task of a kind (about one subject) is open at a time: while one is queued
    or running, that one is returned. A new task goes to a listening session if
    there is one; otherwise the app starts its own agent when ``app_may_start``;
    otherwise it waits in the queue.
    """
    task = await current(kind, subject_id)
    if task is None or task["status"] not in ("queued", "running"):
        task = await db.create_agent_task(kind, subject_id)
    if task["status"] != "queued":
        return task
    if listening():
        if app_may_start:
            timer = asyncio.create_task(_step_in_if_not_taken(task["task_id"]))
            _timers.add(timer)
            timer.add_done_callback(_timers.discard)
    elif app_may_start:
        await start_app_run(task["task_id"])
    return await db.get_agent_task(task["task_id"]) or task


async def wait_for_task(timeout_seconds: float) -> dict[str, Any] | None:
    """Wait as an open agent session for work, take the first task, and return it.

    While it waits, the app knows a session is there. None when nothing came in
    ``timeout_seconds`` (0 looks once and returns).
    """
    deadline = time.monotonic() + max(0.0, timeout_seconds)
    try:
        while True:
            mark_listening()
            waiting = await db.next_queued_agent_task()
            if waiting is not None:
                claimed = await db.claim_agent_task(waiting["task_id"], SESSION)
                if claimed is not None:
                    return claimed
                continue  # the app took that one a moment ago; look again
            if time.monotonic() >= deadline:
                return None
            await asyncio.sleep(POLL_SECONDS)
    finally:
        stop_listening()


async def complete(
    task_id: str, *, summary: str | None, error: str | None
) -> dict[str, Any] | None:
    """Record what an agent session did with a task it took. None if it has none."""
    summary = (summary or "").strip()[:MAX_SUMMARY_CHARACTERS] or None
    error = (error or "").strip()[:MAX_SUMMARY_CHARACTERS] or None
    return await db.finish_agent_task(task_id, summary=summary, error=error)


async def instructions(task: dict[str, Any]) -> str:
    """What an agent session that took ``task`` is to do.

    For a long task this is a hand-over: ``worker_instructions`` has the steps.
    """
    return agent_runner.session_instructions(
        task["kind"],
        task["task_id"],
        ask_questions=await _may_ask(task["kind"]),
        subject_id=task["subject_id"],
    )


async def worker_instructions(task: dict[str, Any]) -> str:
    """Every step of ``task``, for whoever does the work."""
    return agent_runner.worker_instructions(
        task["kind"],
        task["task_id"],
        ask_questions=await _may_ask(task["kind"]),
        subject_id=task["subject_id"],
    )


async def cancel_background_work() -> None:
    """Stop this process's runs and timers (app shutdown, and between tests)."""
    pending = [*_app_runs.values(), *_timers]
    for task in pending:
        task.cancel()
    await asyncio.gather(*pending, return_exceptions=True)
