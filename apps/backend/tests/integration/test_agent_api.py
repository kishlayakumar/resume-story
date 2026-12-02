"""An uploaded master CV goes to the user's agent, and the app says who has it."""

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient

from app.database import Database
from app.main import app
from app.services import agent_runner, agent_tasks

pytestmark = pytest.mark.integration

MASTER = b"# Ada Lovelace\n\nAnalytical Engines, London, Jan 2020 to Present.\n"


class FakeClaudeCode:
    """Stands in for the process the app starts: counts starts, ends on demand."""

    def __init__(self) -> None:
        self.starts = 0
        self.prompts: list[str] = []
        self.release = asyncio.Event()
        self.release.set()
        self.reply: dict[str, Any] = {
            "subtype": "success",
            "is_error": False,
            "total_cost_usd": 0.31,
            "result": "Covers 1 role since 2020. Saved it. Asked 9 questions.",
        }

    async def execute(
        self,
        args: list[str],
        prompt: str,
        extra_env: dict[str, str] | None = None,
        timeout: float | None = None,
    ) -> tuple[bytes, bytes, int | None]:
        del args, extra_env, timeout
        self.prompts.append(prompt)
        self.starts += 1
        await self.release.wait()
        return json.dumps(self.reply).encode(), b"", 0


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as http:
        yield http


@pytest.fixture
def agent_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.routers.profile._agent_mode", lambda: True)
    monkeypatch.setattr("app.routers.agent._agent_mode", lambda: True)
    monkeypatch.setattr("app.routers.applications._agent_mode", lambda: True)


@pytest.fixture
def claude(monkeypatch: pytest.MonkeyPatch, agent_mode: None) -> FakeClaudeCode:
    """Agent mode on a machine that has Claude Code, with a fake process."""
    fake = FakeClaudeCode()
    monkeypatch.setattr(agent_runner, "available", lambda: True)
    monkeypatch.setattr(agent_runner, "_execute", fake.execute)
    return fake


async def _upload(client: AsyncClient) -> Any:
    return await client.post(
        "/api/v1/profile/master",
        files={"file": ("master-cv.md", MASTER, "text/markdown")},
    )


async def _settle() -> None:
    await asyncio.gather(*agent_tasks._app_runs.values(), *agent_tasks._timers)


async def _state(client: AsyncClient) -> Any:
    return (await client.get("/api/v1/agent")).json()


async def test_an_upload_waits_in_the_queue_for_an_agent_session(
    isolated_db: Database, client: AsyncClient, agent_mode: None
) -> None:
    """Any agent: nothing is started, and nothing is lost."""
    uploaded = await _upload(client)
    assert uploaded.status_code == 200
    assert uploaded.json()["review_started"] is True

    waiting = await _state(client)
    assert waiting["listening"] is False and waiting["available"] is False
    assert waiting["run"]["status"] == "queued" and waiting["run"]["worker"] is None

    # A session loads the skill, finds the task and does it.
    taken = await agent_tasks.wait_for_task(0)
    assert taken is not None and taken["task_id"] == waiting["run"]["run_id"]
    running = (await _state(client))["run"]
    assert (running["status"], running["worker"]) == ("running", "session")

    await agent_tasks.complete(
        taken["task_id"], summary="Read 1 role. Asked 9 questions.", error=None
    )
    done = (await _state(client))["run"]
    assert (done["status"], done["summary"]) == (
        "done",
        "Read 1 role. Asked 9 questions.",
    )


async def test_the_app_says_when_a_session_is_listening_and_leaves_the_task_to_it(
    isolated_db: Database,
    client: AsyncClient,
    claude: FakeClaudeCode,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(agent_tasks, "POLL_SECONDS", 0.01)
    waiter = asyncio.create_task(agent_tasks.wait_for_task(5))
    await asyncio.sleep(0.05)
    assert (await _state(client))["listening"] is True

    assert (await _upload(client)).json()["review_started"] is True
    taken = await asyncio.wait_for(waiter, timeout=2)

    assert taken is not None
    run = (await _state(client))["run"]
    assert (run["status"], run["worker"]) == ("running", "session")
    # Claude Code is installed, and was not started: the open session has it.
    assert claude.starts == 0


async def test_with_no_session_open_the_app_starts_claude_code(
    isolated_db: Database, client: AsyncClient, claude: FakeClaudeCode
) -> None:
    claude.release.clear()

    assert (await _upload(client)).json()["review_started"] is True

    running = await _state(client)
    assert running["available"] is True and running["auto_start"] is True
    assert (running["run"]["status"], running["run"]["worker"]) == ("running", "app")
    # A second upload while it reads does not start a second run.
    assert (await _upload(client)).json()["review_started"] is True

    claude.release.set()
    await _settle()

    done = (await _state(client))["run"]
    assert done["status"] == "done" and done["error"] is None
    assert done["summary"] == "Covers 1 role since 2020. Saved it. Asked 9 questions."
    assert done["cost_usd"] == 0.31
    assert claude.starts == 1


async def test_switched_off_the_app_starts_nothing_until_asked(
    isolated_db: Database, client: AsyncClient, claude: FakeClaudeCode
) -> None:
    saved = await client.put("/api/v1/agent", json={"auto_start": False})
    assert saved.status_code == 200 and saved.json()["auto_start"] is False
    # It is a stored setting, not a value held by the request.
    assert (await _state(client))["auto_start"] is False

    uploaded = await _upload(client)

    # The task is queued for a session, and no process was started.
    assert uploaded.json()["review_started"] is True
    assert (await _state(client))["run"]["status"] == "queued"
    assert claude.starts == 0

    # Asked for by hand, the app does start its agent, on the task that waited.
    started = await client.post("/api/v1/agent/runs", json={})
    assert started.status_code == 200
    assert started.json()["run"]["worker"] == "app"
    await _settle()
    assert claude.starts == 1
    assert (await _state(client))["run"]["status"] == "done"


async def test_with_the_apps_own_model_nothing_is_handed_over(
    isolated_db: Database,
    client: AsyncClient,
    claude: FakeClaudeCode,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from unittest.mock import AsyncMock

    monkeypatch.setattr("app.routers.profile._agent_mode", lambda: False)
    monkeypatch.setattr("app.routers.agent._agent_mode", lambda: False)
    monkeypatch.setattr(
        "app.routers.profile.parse_resume_to_json",
        AsyncMock(side_effect=RuntimeError("no model in this test")),
    )

    uploaded = await _upload(client)

    assert uploaded.status_code == 200
    assert uploaded.json()["review_started"] is False
    assert claude.starts == 0
    state = await _state(client)
    assert state["available"] is False and state["run"] is None
    assert (await client.post("/api/v1/agent/runs", json={})).status_code == 409


async def test_a_task_needs_a_master_cv(
    isolated_db: Database, client: AsyncClient, claude: FakeClaudeCode
) -> None:
    response = await client.post("/api/v1/agent/runs", json={})

    assert response.status_code == 400
    assert claude.starts == 0
    assert (await _state(client))["run"] is None


async def test_a_failed_run_says_why_and_can_be_started_again(
    isolated_db: Database, client: AsyncClient, claude: FakeClaudeCode
) -> None:
    claude.reply = {"subtype": "error_max_budget_usd", "is_error": True, "result": ""}

    assert (await _upload(client)).json()["review_started"] is True
    await _settle()

    failed = (await _state(client))["run"]
    assert failed["status"] == "failed" and failed["summary"] is None
    assert "spending limit" in failed["error"]

    claude.reply = {"subtype": "success", "is_error": False, "result": "Saved it."}
    again = await client.post("/api/v1/agent/runs", json={})
    assert again.status_code == 200
    assert again.json()["run"]["run_id"] != failed["run_id"]
    await _settle()

    run = (await _state(client))["run"]
    assert (run["status"], run["summary"]) == ("done", "Saved it.")
    assert claude.starts == 2


async def test_a_queue_that_cannot_be_written_never_fails_the_upload(
    isolated_db: Database,
    client: AsyncClient,
    agent_mode: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def broken(kind: str, *, app_may_start: bool) -> Any:
        del kind, app_may_start
        raise RuntimeError("disk full")

    monkeypatch.setattr(agent_tasks, "submit", broken)

    uploaded = await _upload(client)

    assert uploaded.status_code == 200
    assert uploaded.json()["review_started"] is False
    assert (await client.get("/api/v1/profile/master")).status_code == 200


async def test_the_user_asks_for_a_round_of_questions(
    isolated_db: Database, client: AsyncClient, claude: FakeClaudeCode
) -> None:
    claude.reply["result"] = "Asked 2 questions about the Head of Platform role."
    await _upload(client)
    await _settle()

    started = await client.post("/api/v1/agent/runs", json={"task": "ask_questions"})
    assert started.status_code == 200
    asking = started.json()["asking"]
    assert (asking["task"], asking["worker"]) == ("ask_questions", "app")
    await _settle()

    state = await _state(client)
    assert state["asking"]["status"] == "done"
    assert (
        state["asking"]["summary"]
        == "Asked 2 questions about the Head of Platform role."
    )
    # The read of the master CV is its own task, and is untouched.
    assert (
        state["run"]["task"] == "review_master_cv" and state["run"]["status"] == "done"
    )
    assert claude.starts == 2


async def test_a_round_is_refused_while_five_questions_wait(
    isolated_db: Database, client: AsyncClient, claude: FakeClaudeCode
) -> None:
    await _upload(client)
    await _settle()
    await isolated_db.save_profile_questions(
        [{"question": f"Question {n}?", "purpose": "Line __"} for n in range(5)],
        limit=200,
    )

    refused = await client.post("/api/v1/agent/runs", json={"task": "ask_questions"})

    assert refused.status_code == 409
    assert "5 questions are still waiting" in refused.json()["detail"]
    assert (await _state(client))["asking"] is None

    # With one skipped there is room again.
    first = (await isolated_db.list_profile_questions())[-1]
    await isolated_db.update_profile_question(
        first["question_id"], {"status": "skipped"}
    )
    allowed = await client.post("/api/v1/agent/runs", json={"task": "ask_questions"})
    assert allowed.status_code == 200 and allowed.json()["asking"] is not None
    await _settle()


async def test_a_round_needs_a_master_cv_and_agent_mode(
    isolated_db: Database, client: AsyncClient, claude: FakeClaudeCode
) -> None:
    missing = await client.post("/api/v1/agent/runs", json={"task": "ask_questions"})
    assert missing.status_code == 400

    unknown = await client.post("/api/v1/agent/runs", json={"task": "tidy_my_desk"})
    assert unknown.status_code == 422
    assert claude.starts == 0


# -- A saved posting goes to the agent ----------------------------------------

POSTING = {
    "job_description": "Platform Engineer at Acme, Berlin. Kubernetes, Terraform, Go.",
    "company": "Acme",
    "role": "Platform Engineer",
    "status": "saved",
    "country": "Germany",
}


async def _save_posting(client: AsyncClient, **changes: Any) -> Any:
    return await client.post("/api/v1/applications", json={**POSTING, **changes})


async def _page(client: AsyncClient, application_id: str) -> Any:
    return (await client.get(f"/api/v1/applications/{application_id}")).json()


async def test_a_saved_posting_waits_in_the_queue_for_an_agent_session(
    isolated_db: Database, client: AsyncClient, agent_mode: None
) -> None:
    assert (await _upload(client)).status_code == 200
    saved = await _save_posting(client)
    assert saved.status_code == 200
    application_id = saved.json()["application_id"]

    page = await _page(client, application_id)
    assert page["agent_run"]["task"] == "prepare_application"
    assert page["agent_run"]["subject_id"] == application_id
    assert (page["agent_run"]["status"], page["agent_run"]["worker"]) == (
        "queued",
        None,
    )

    # The master CV was handed over first; the session takes that, then this.
    first = await agent_tasks.wait_for_task(0)
    assert first is not None and first["kind"] == "review_master_cv"
    taken = await agent_tasks.wait_for_task(0)
    assert taken is not None and taken["subject_id"] == application_id
    assert (await _page(client, application_id))["agent_run"]["worker"] == "session"

    await agent_tasks.complete(
        taken["task_id"], summary="Fit 71%. Resume saved, 2 pages.", error=None
    )
    done = (await _page(client, application_id))["agent_run"]
    assert (done["status"], done["summary"]) == (
        "done",
        "Fit 71%. Resume saved, 2 pages.",
    )
    # Another application has no task of its own until it is saved.
    other = (await _save_posting(client, company="Globex")).json()["application_id"]
    assert (await _page(client, other))["agent_run"]["status"] == "queued"
    assert (await _page(client, other))["agent_run"]["run_id"] != done["run_id"]


async def test_with_no_session_open_the_app_prepares_the_application(
    isolated_db: Database, client: AsyncClient, claude: FakeClaudeCode
) -> None:
    assert (await _upload(client)).status_code == 200
    await _settle()
    claude.release.clear()

    application_id = (await _save_posting(client)).json()["application_id"]

    running = (await _page(client, application_id))["agent_run"]
    assert (running["status"], running["worker"]) == ("running", "app")
    claude.release.set()
    await _settle()
    assert f"get_application application_id={application_id}" in claude.prompts[-1]
    assert (await _page(client, application_id))["agent_run"]["status"] == "done"


async def test_a_job_already_applied_to_is_only_tracked(
    isolated_db: Database, client: AsyncClient, claude: FakeClaudeCode
) -> None:
    """A card added for an application sent elsewhere needs no documents written."""
    assert (await _upload(client)).status_code == 200
    await _settle()
    starts = claude.starts

    tracked = await _save_posting(client, status="applied")

    assert tracked.status_code == 200
    assert (await _page(client, tracked.json()["application_id"]))["agent_run"] is None
    assert claude.starts == starts


async def test_with_the_apps_own_model_a_saved_posting_is_not_handed_over(
    isolated_db: Database,
    client: AsyncClient,
    claude: FakeClaudeCode,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert (await _upload(client)).status_code == 200
    await _settle()
    starts = claude.starts
    monkeypatch.setattr("app.routers.applications._agent_mode", lambda: False)

    application_id = (await _save_posting(client)).json()["application_id"]

    assert (await _page(client, application_id))["agent_run"] is None
    assert claude.starts == starts


async def test_a_queue_that_cannot_be_written_never_fails_saving_a_posting(
    isolated_db: Database,
    client: AsyncClient,
    agent_mode: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert (await _upload(client)).status_code == 200

    async def broken(*args: Any, **kwargs: Any) -> Any:
        del args, kwargs
        raise RuntimeError("disk full")

    monkeypatch.setattr(agent_tasks, "submit", broken)

    saved = await _save_posting(client)

    assert saved.status_code == 200
    assert len(await isolated_db.list_applications()) == 1


async def test_the_user_hands_an_application_over_by_hand(
    isolated_db: Database, client: AsyncClient, agent_mode: None
) -> None:
    """A posting saved before this existed, or a task that failed, is started here."""
    assert (await _upload(client)).status_code == 200
    card = await isolated_db.create_manual_application(
        content="Platform Engineer at Acme.",
        resume_id=(await isolated_db.get_master_resume())["resume_id"],
        status="saved",
        company="Acme",
        role="Platform Engineer",
        notes=None,
        metadata={},
    )
    application_id = card["application_id"]
    assert (await _page(client, application_id))["agent_run"] is None

    missing = await client.post(
        "/api/v1/agent/runs", json={"task": "prepare_application"}
    )
    unknown = await client.post(
        "/api/v1/agent/runs",
        json={"task": "prepare_application", "application_id": "nope"},
    )
    assert (missing.status_code, unknown.status_code) == (404, 404)

    started = await client.post(
        "/api/v1/agent/runs",
        json={"task": "prepare_application", "application_id": application_id},
    )
    assert started.status_code == 200
    queued = (await _page(client, application_id))["agent_run"]
    assert queued["status"] == "queued"

    # A failed task says why, and can be handed over again.
    await agent_tasks.wait_for_task(0)  # the read of the master CV
    taken = await agent_tasks.wait_for_task(0)
    assert taken is not None
    await agent_tasks.complete(
        taken["task_id"], summary="", error="The posting is empty."
    )
    failed = (await _page(client, application_id))["agent_run"]
    assert (failed["status"], failed["error"]) == ("failed", "The posting is empty.")
    again = await client.post(
        "/api/v1/agent/runs",
        json={"task": "prepare_application", "application_id": application_id},
    )
    assert again.status_code == 200
    retried = (await _page(client, application_id))["agent_run"]
    assert retried["status"] == "queued" and retried["run_id"] != failed["run_id"]


async def test_the_user_has_the_empty_answers_written(
    isolated_db: Database, client: AsyncClient, claude: FakeClaudeCode
) -> None:
    """The button on the Answers page: no prompt to copy, the work goes on the queue."""
    assert (await _upload(client)).status_code == 200
    await agent_tasks.cancel_background_work()  # the read of the master CV
    claude.prompts.clear()

    started = await client.post("/api/v1/agent/runs", json={"task": "write_answers"})
    assert started.status_code == 200
    run = (await client.get("/api/v1/answers")).json()["agent_run"]
    assert (run["task"], run["subject_id"]) == ("write_answers", "reusable")
    await asyncio.gather(*agent_tasks._app_runs.values())
    # The run was told to write the reusable answers, from the master CV alone.
    assert "save_answers answers:=@" in claude.prompts[-1]
    assert "resume_id" not in claude.prompts[-1].split("MANUAL")[0]
    done = (await client.get("/api/v1/answers")).json()["agent_run"]
    assert done["status"] == "done"

    # One application's answers are their own task, about its resume.
    master = await isolated_db.get_master_resume()
    unknown = await client.post(
        "/api/v1/agent/runs", json={"task": "write_answers", "resume_id": "nope"}
    )
    assert unknown.status_code == 404
    own = await client.post(
        "/api/v1/agent/runs",
        json={"task": "write_answers", "resume_id": master["resume_id"]},
    )
    assert own.status_code == 200
    await asyncio.gather(*agent_tasks._app_runs.values())
    assert f"save_answers resume_id={master['resume_id']}" in claude.prompts[-1]
    listed = await client.get(f"/api/v1/answers?resume_id={master['resume_id']}")
    assert listed.json()["agent_run"]["subject_id"] == master["resume_id"]


async def test_a_rejection_is_reviewed_through_the_queue(
    isolated_db: Database, client: AsyncClient, agent_mode: None
) -> None:
    assert (await _upload(client)).status_code == 200
    card = await isolated_db.create_manual_application(
        content="Platform Engineer at Acme.",
        resume_id=(await isolated_db.get_master_resume())["resume_id"],
        status="applied",
        company="Acme",
        role="Platform Engineer",
        notes=None,
        metadata={},
    )
    application_id = card["application_id"]
    request = {"task": "review_rejection", "application_id": application_id}

    # Only a rejected application has a rejection to review.
    early = await client.post("/api/v1/agent/runs", json=request)
    assert early.status_code == 409
    assert "rejection_run" not in (await _page(client, application_id)) or (
        (await _page(client, application_id))["rejection_run"] is None
    )
    unknown = await client.post(
        "/api/v1/agent/runs",
        json={"task": "review_rejection", "application_id": "nope"},
    )
    assert unknown.status_code == 404

    await isolated_db.update_application(application_id, {"status": "rejected"})
    assert (await client.post("/api/v1/agent/runs", json=request)).status_code == 200
    queued = (await _page(client, application_id))["rejection_run"]
    assert (queued["task"], queued["status"]) == ("review_rejection", "queued")

    await agent_tasks.wait_for_task(0)  # the read of the master CV
    taken = await agent_tasks.wait_for_task(0)
    assert taken is not None and taken["kind"] == "review_rejection"
    steps = await agent_tasks.instructions(taken)
    assert f"get_application application_id={application_id}" in steps
    await agent_tasks.complete(
        taken["task_id"], summary="It ended at the screen: pay.", error=None
    )
    done = (await _page(client, application_id))["rejection_run"]
    assert (done["status"], done["summary"]) == ("done", "It ended at the screen: pay.")
    # The application's own task is another one.
    assert (await _page(client, application_id))["agent_run"] is None
