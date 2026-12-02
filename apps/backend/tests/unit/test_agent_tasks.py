"""The queue of work for the user's agent: who takes a task, and what is kept."""

import asyncio
import json
import os
import time
from typing import Any

import pytest

from app.database import Database
from app.services import agent_runner, agent_tasks

pytestmark = pytest.mark.unit

KIND = "review_master_cv"


class FakeClaudeCode:
    """Stands in for the process the app starts: counts starts, ends on demand."""

    def __init__(self) -> None:
        self.starts = 0
        self.prompts: list[str] = []
        self.environments: list[dict[str, str] | None] = []
        self.release = asyncio.Event()
        self.release.set()
        self.reply: dict[str, Any] = {
            "subtype": "success",
            "is_error": False,
            "total_cost_usd": 0.2,
            "result": "Saved it. Asked 9 questions.",
        }

    async def execute(
        self,
        args: list[str],
        prompt: str,
        extra_env: dict[str, str] | None = None,
        timeout: float | None = None,
    ) -> tuple[bytes, bytes, int | None]:
        del args, timeout
        self.starts += 1
        self.prompts.append(prompt)
        self.environments.append(extra_env)
        await self.release.wait()
        return json.dumps(self.reply).encode(), b"", 0


@pytest.fixture
def claude(monkeypatch: pytest.MonkeyPatch) -> FakeClaudeCode:
    """A machine with Claude Code installed, and a fake process."""
    fake = FakeClaudeCode()
    monkeypatch.setattr(agent_runner, "available", lambda: True)
    monkeypatch.setattr(agent_runner, "_execute", fake.execute)
    return fake


async def _settle() -> None:
    await asyncio.gather(*agent_tasks._app_runs.values(), *agent_tasks._timers)


async def test_with_nobody_there_a_task_waits_and_is_not_lost(
    isolated_db: Database,
) -> None:
    task = await agent_tasks.submit(KIND, app_may_start=False)

    assert (task["status"], task["worker"]) == ("queued", None)
    # It is on disk: a session that loads the skill later finds it.
    assert (await isolated_db.next_queued_agent_task())["task_id"] == task["task_id"]
    # Asking again does not queue a second one.
    again = await agent_tasks.submit(KIND, app_may_start=False)
    assert again["task_id"] == task["task_id"]


async def test_an_open_session_takes_the_task_and_reports(
    isolated_db: Database,
) -> None:
    queued = await agent_tasks.submit(KIND, app_may_start=False)

    taken = await agent_tasks.wait_for_task(0)

    assert taken is not None and taken["task_id"] == queued["task_id"]
    assert (taken["status"], taken["worker"]) == ("running", "session")
    told = await agent_tasks.instructions(taken)
    assert "complete_agent_task task_id=" + taken["task_id"] in told
    # It is taken once: a second session finds nothing.
    assert await agent_tasks.wait_for_task(0) is None

    done = await agent_tasks.complete(
        taken["task_id"], summary="  Read 3 roles. Asked 9 questions.  ", error=None
    )
    assert done is not None
    assert (done["status"], done["summary"]) == (
        "done",
        "Read 3 roles. Asked 9 questions.",
    )
    assert done["finished_at"] is not None
    # A report is given once.
    assert (
        await agent_tasks.complete(taken["task_id"], summary="again", error=None)
        is None
    )
    # The next upload is a new task.
    assert (await agent_tasks.submit(KIND, app_may_start=False))["task_id"] != taken[
        "task_id"
    ]


async def test_a_session_that_could_not_do_it_says_why(isolated_db: Database) -> None:
    await agent_tasks.submit(KIND, app_may_start=False)
    taken = await agent_tasks.wait_for_task(0)
    assert taken is not None

    failed = await agent_tasks.complete(
        taken["task_id"], summary="", error="The document is empty."
    )

    assert failed is not None
    assert (failed["status"], failed["error"]) == ("failed", "The document is empty.")


async def test_a_waiting_session_is_seen_and_gets_work_that_arrives(
    isolated_db: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(agent_tasks, "POLL_SECONDS", 0.01)
    assert agent_tasks.listening() is False

    waiter = asyncio.create_task(agent_tasks.wait_for_task(5))
    await asyncio.sleep(0.05)
    assert agent_tasks.listening() is True

    queued = await agent_tasks.submit(KIND, app_may_start=False)
    taken = await asyncio.wait_for(waiter, timeout=2)

    assert taken is not None and taken["task_id"] == queued["task_id"]
    # It stopped waiting to do the work.
    assert agent_tasks.listening() is False


async def test_waiting_ends_empty_handed_after_the_timeout(
    isolated_db: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(agent_tasks, "POLL_SECONDS", 0.01)

    assert await agent_tasks.wait_for_task(0.05) is None
    assert agent_tasks.listening() is False


async def test_a_listener_that_went_quiet_is_not_counted(
    isolated_db: Database,
) -> None:
    agent_tasks.mark_listening()
    assert agent_tasks.listening() is True

    old = time.time() - agent_tasks.LISTENER_FRESH_SECONDS - 1
    os.utime(agent_tasks._listener_path(), (old, old))

    assert agent_tasks.listening() is False


async def test_with_no_session_the_app_starts_its_own_agent(
    isolated_db: Database, claude: FakeClaudeCode
) -> None:
    claude.release.clear()

    task = await agent_tasks.submit(KIND, app_may_start=True)
    assert (task["status"], task["worker"]) == ("running", "app")
    # A second upload while it reads joins the same task.
    assert (await agent_tasks.submit(KIND, app_may_start=True))["task_id"] == task[
        "task_id"
    ]

    claude.release.set()
    await _settle()

    done = await agent_tasks.current(KIND)
    assert done is not None
    assert (done["status"], done["summary"]) == ("done", "Saved it. Asked 9 questions.")
    assert done["cost_usd"] == 0.2
    assert claude.starts == 1


async def test_a_listening_session_is_given_the_task_first(
    isolated_db: Database, claude: FakeClaudeCode, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(agent_tasks, "POLL_SECONDS", 0.01)
    monkeypatch.setattr(agent_tasks, "PICKUP_GRACE_SECONDS", 0.2)
    waiter = asyncio.create_task(agent_tasks.wait_for_task(5))
    await asyncio.sleep(0.05)

    await agent_tasks.submit(KIND, app_may_start=True)
    taken = await asyncio.wait_for(waiter, timeout=2)
    await _settle()  # the app's timer runs out and finds the task taken

    assert taken is not None and taken["worker"] == "session"
    assert claude.starts == 0
    assert (await agent_tasks.current(KIND))["worker"] == "session"


async def test_the_app_steps_in_when_a_listener_does_not_take_the_task(
    isolated_db: Database, claude: FakeClaudeCode, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(agent_tasks, "PICKUP_GRACE_SECONDS", 0.05)
    # A session said it was listening a moment ago, and is gone.
    agent_tasks.mark_listening()

    task = await agent_tasks.submit(KIND, app_may_start=True)
    assert task["status"] == "queued"
    await _settle()
    await _settle()

    done = await agent_tasks.current(KIND)
    assert done is not None and (done["status"], done["worker"]) == ("done", "app")
    assert claude.starts == 1


async def test_a_failed_run_of_the_app_says_why(
    isolated_db: Database, claude: FakeClaudeCode
) -> None:
    claude.reply = {"subtype": "error_max_budget_usd", "is_error": True, "result": ""}

    await agent_tasks.submit(KIND, app_may_start=True)
    await _settle()

    failed = await agent_tasks.current(KIND)
    assert failed is not None and failed["status"] == "failed"
    assert "spending limit" in failed["error"]


async def test_a_task_whose_agent_is_gone_is_closed_not_left_running(
    isolated_db: Database,
) -> None:
    # The app took it, and this process has no such run: the app was restarted.
    orphan = await isolated_db.create_agent_task(KIND)
    await isolated_db.claim_agent_task(orphan["task_id"], agent_tasks.APP)

    closed = await agent_tasks.current(KIND)

    assert closed is not None and closed["status"] == "failed"
    assert "restarted" in closed["error"]

    # A session took it long ago and never reported.
    await agent_tasks.submit(KIND, app_may_start=False)
    taken = await agent_tasks.wait_for_task(0)
    assert taken is not None
    assert (await agent_tasks.current(KIND))["status"] == "running"
    agent_tasks.SESSION_STALE_SECONDS, kept = -1.0, agent_tasks.SESSION_STALE_SECONDS
    try:
        gone = await agent_tasks.current(KIND)
    finally:
        agent_tasks.SESSION_STALE_SECONDS = kept
    assert gone is not None and gone["status"] == "failed"
    assert "did not report back" in gone["error"]


async def test_a_long_report_is_cut_to_what_the_page_shows(
    isolated_db: Database,
) -> None:
    await agent_tasks.submit(KIND, app_may_start=False)
    taken = await agent_tasks.wait_for_task(0)
    assert taken is not None

    done = await agent_tasks.complete(taken["task_id"], summary="x" * 9000, error=None)

    assert done is not None and len(done["summary"]) == 1500


async def test_the_user_is_asked_once_and_never_again_by_a_read(
    isolated_db: Database, claude: FakeClaudeCode
) -> None:
    """The loop that asked 90 questions: every read asked a new round."""
    from app.mcp_server.tools.save_career_questions import NEW_QUESTIONS_VARIABLE

    assert await agent_tasks.questions_wanted() is True
    await agent_tasks.submit(KIND, app_may_start=True)
    await _settle()
    assert "at most 5 questions, once" in claude.prompts[0]
    assert claude.environments[0] is None

    # The first read asked something. The user answers, and has it read again.
    await isolated_db.save_profile_questions(
        [{"question": "How many people reported to you as team lead?"}], limit=200
    )
    assert await agent_tasks.questions_wanted() is False
    await agent_tasks.submit(KIND, app_may_start=True)
    await _settle()

    assert "Ask no new questions" in claude.prompts[1]
    assert "at most 5 questions" not in claude.prompts[1]
    assert claude.environments[1] == {NEW_QUESTIONS_VARIABLE: "off"}

    # An open session that takes a later read is told the same.
    await agent_tasks.submit(KIND, app_may_start=False)
    taken = await agent_tasks.wait_for_task(0)
    assert taken is not None
    assert "Ask no new questions" in await agent_tasks.instructions(taken)


async def test_questions_the_app_or_the_user_put_there_do_not_close_the_first_round(
    isolated_db: Database,
) -> None:
    await isolated_db.save_profile_questions(
        [
            {
                "question": "Notice period?",
                "key": "notice_period",
                "source": "standard",
            },
            {"question": "Kubernetes?", "source": "gap", "job_id": "j1"},
            {"question": "My own note", "answer": "Ran it.", "source": "user"},
        ],
        limit=200,
    )

    assert await agent_tasks.questions_wanted() is True


async def test_a_round_of_questions_runs_beside_a_read_and_may_ask(
    isolated_db: Database, claude: FakeClaudeCode
) -> None:
    # The user was asked before, so a read no longer asks.
    await isolated_db.save_profile_questions(
        [{"question": "Team size?", "purpose": "Led a team of __"}], limit=200
    )
    assert await agent_tasks.questions_wanted() is False
    assert await agent_tasks.waiting_questions() == 1

    round_ = await agent_tasks.submit("ask_questions", app_may_start=True)
    read = await agent_tasks.submit(KIND, app_may_start=True)
    assert round_["task_id"] != read["task_id"]
    await _settle()

    # The round they asked for may ask; the read may not.
    by_task = dict(zip(claude.prompts, claude.environments, strict=True))
    asked = next(
        p for p in by_task if "find what the user's master CV still lacks" in p
    )
    reading = next(p for p in by_task if "read the user's master CV into" in p)
    assert by_task[asked] is None
    assert by_task[reading] is not None
    assert "Decide whether the master CV is full" in asked
    assert (await agent_tasks.current("ask_questions"))["status"] == "done"
    assert (await agent_tasks.current(KIND))["status"] == "done"


async def test_a_session_takes_a_round_and_is_told_what_full_means(
    isolated_db: Database,
) -> None:
    await agent_tasks.submit("ask_questions", app_may_start=False)

    taken = await agent_tasks.wait_for_task(0)

    assert taken is not None and taken["kind"] == "ask_questions"
    told = await agent_tasks.instructions(taken)
    assert "A master CV does get full" in told
    assert "complete_agent_task task_id=" + taken["task_id"] in told


# -- One task per application ------------------------------------------------

APPLICATION = "prepare_application"


async def test_each_application_has_its_own_task(isolated_db: Database) -> None:
    first = await agent_tasks.submit(
        APPLICATION, subject_id="app-1", app_may_start=False
    )
    second = await agent_tasks.submit(
        APPLICATION, subject_id="app-2", app_may_start=False
    )

    assert first["task_id"] != second["task_id"]
    assert (first["subject_id"], second["subject_id"]) == ("app-1", "app-2")
    # The same application handed over twice is one task.
    again = await agent_tasks.submit(
        APPLICATION, subject_id="app-1", app_may_start=False
    )
    assert again["task_id"] == first["task_id"]
    # Each page sees its own.
    assert (await agent_tasks.current(APPLICATION, "app-2"))["task_id"] == second[
        "task_id"
    ]
    assert await agent_tasks.current(APPLICATION, "app-3") is None
    # A read of the master CV runs beside them.
    read = await agent_tasks.submit(KIND, app_may_start=False)
    assert read["subject_id"] is None and read["task_id"] != first["task_id"]


async def test_a_session_is_handed_an_application_and_its_worker_reads_the_steps(
    isolated_db: Database,
) -> None:
    await agent_tasks.submit(APPLICATION, subject_id="app-1", app_may_start=False)

    taken = await agent_tasks.wait_for_task(0)

    assert taken is not None
    assert (taken["kind"], taken["subject_id"]) == (APPLICATION, "app-1")
    handed = await agent_tasks.instructions(taken)
    assert f"get_agent_task task_id={taken['task_id']}" in handed
    assert "tailor_and_verify" not in handed
    steps = await agent_tasks.worker_instructions(taken)
    assert "get_application application_id=app-1" in steps
    assert f"complete_agent_task task_id={taken['task_id']}" in steps

    done = await agent_tasks.complete(
        taken["task_id"], summary="Fit 71%. Resume saved.", error=None
    )
    assert done is not None and done["status"] == "done"
    # The page of that application shows the report.
    shown = await agent_tasks.current(APPLICATION, "app-1")
    assert shown is not None and shown["summary"] == "Fit 71%. Resume saved."


async def test_the_app_prepares_an_application_itself_when_no_session_is_open(
    isolated_db: Database, claude: FakeClaudeCode
) -> None:
    task = await agent_tasks.submit(APPLICATION, subject_id="app-1", app_may_start=True)
    assert (task["status"], task["worker"]) == ("running", "app")

    await _settle()

    assert claude.starts == 1
    assert "get_application application_id=app-1" in claude.prompts[0]
    # An application is written from the master CV: it may not add questions.
    assert claude.environments[0] is not None
    done = await agent_tasks.current(APPLICATION, "app-1")
    assert done is not None and done["status"] == "done"


async def test_an_application_whose_agent_is_gone_can_be_handed_over_again(
    isolated_db: Database,
) -> None:
    first = await agent_tasks.submit(
        APPLICATION, subject_id="app-1", app_may_start=False
    )
    taken = await agent_tasks.wait_for_task(0)
    assert taken is not None
    await agent_tasks.complete(taken["task_id"], summary="", error="No web access.")

    again = await agent_tasks.submit(
        APPLICATION, subject_id="app-1", app_may_start=False
    )

    assert again["task_id"] != first["task_id"] and again["status"] == "queued"


async def test_only_a_read_and_a_round_may_ask_the_user_anything(
    isolated_db: Database,
) -> None:
    """Work made from what is already there never adds questions for the user."""
    del isolated_db
    # Nothing was asked yet, so a first read of the master CV may ask.
    assert await agent_tasks._may_ask("review_master_cv") is True
    assert await agent_tasks._may_ask("ask_questions") is True
    for kind in ("prepare_application", "write_answers", "review_rejection"):
        assert await agent_tasks._may_ask(kind) is False, kind
    # Every kind on the queue has its commands, its title and its steps.
    for kind in agent_tasks.KINDS:
        assert kind in agent_runner.TASK_COMMANDS, kind
        assert kind in agent_runner._TASK_TITLES, kind
