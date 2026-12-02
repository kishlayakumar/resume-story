"""Answers to recruiter questions, the home overview and the countries list."""

from collections.abc import AsyncIterator
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient

from app.database import MAX_MASTER_RESUMES, Database
from app.main import app
from app.schemas.answers import MAX_ANSWERS_PER_SCOPE
from app.services.answers import STANDARD_QUESTIONS

pytestmark = pytest.mark.integration


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as http:
        yield http


async def _tailored(db: Database, country: str | None = "Germany") -> dict[str, Any]:
    """A master, a job and a tailored resume linked to it, with a tracker card."""
    master = await db.create_resume_atomic_master(content="master", title="Master")
    metadata = {"company": "Acme", "role": "Platform Engineer"}
    if country:
        metadata["country"] = country
    job = await db.create_job("Platform Engineer at Acme", metadata=metadata)
    tailored = await db.create_tailored_resume(
        request_id="req-1",
        original_resume_id=master["resume_id"],
        job_id=job["job_id"],
        resume_fields={
            "content": "{}",
            "content_type": "json",
            "is_master": False,
            "parent_id": master["resume_id"],
            "processing_status": "ready",
            "title": "Platform Engineer @ Acme",
        },
        improvements=[],
        ats_score={"score": {"overall_score": 81.5}, "calculated_at": "2026-01-01"},
    )
    await db.create_application(
        job_id=job["job_id"],
        resume_id=tailored["resume_id"],
        master_resume_id=master["resume_id"],
        status="saved",
        company="Acme",
        role="Platform Engineer @ Acme",
    )
    return tailored


async def test_the_reusable_answers_start_as_the_standard_questions(
    isolated_db: Database, client: AsyncClient
) -> None:
    first = (await client.get("/api/v1/answers")).json()
    assert first["resume_id"] is None
    assert [item["key"] for item in first["items"]] == [
        key for key, _ in STANDARD_QUESTIONS
    ]
    assert {item["status"] for item in first["items"]} == {"needs_input"}
    assert all(item["answer"] == "" for item in first["items"])
    # A second read returns the same rows instead of seeding again.
    second = (await client.get("/api/v1/answers")).json()
    assert [i["answer_id"] for i in second["items"]] == [
        i["answer_id"] for i in first["items"]
    ]


async def test_saving_text_marks_an_answer_ready_and_clearing_it_asks_again(
    isolated_db: Database, client: AsyncClient
) -> None:
    salary = (await client.get("/api/v1/answers")).json()["items"][0]
    saved = await client.patch(
        f"/api/v1/answers/{salary['answer_id']}", json={"answer": "  EUR 150,000  "}
    )
    assert saved.status_code == 200
    assert saved.json()["answer"] == "EUR 150,000"
    assert saved.json()["status"] == "ready"

    cleared = await client.patch(
        f"/api/v1/answers/{salary['answer_id']}", json={"answer": "   "}
    )
    assert cleared.json()["status"] == "needs_input"
    assert cleared.json()["answer"] == ""

    drafted = await client.patch(
        f"/api/v1/answers/{salary['answer_id']}",
        json={"answer": "EUR 60,000 to 70,000", "status": "draft"},
    )
    assert drafted.json()["status"] == "draft"


async def test_a_question_can_be_added_edited_and_deleted(
    isolated_db: Database, client: AsyncClient
) -> None:
    created = await client.post(
        "/api/v1/answers", json={"question": "  Do you have a driving licence?  "}
    )
    assert created.status_code == 200
    answer = created.json()
    assert answer["question"] == "Do you have a driving licence?"
    assert answer["status"] == "needs_input" and answer["key"] is None

    renamed = await client.patch(
        f"/api/v1/answers/{answer['answer_id']}",
        json={"question": "Do you hold a driving licence?"},
    )
    assert renamed.json()["question"] == "Do you hold a driving licence?"

    listed = (await client.get("/api/v1/answers")).json()["items"]
    assert len(listed) == len(STANDARD_QUESTIONS) + 1
    assert listed[-1]["answer_id"] == answer["answer_id"]

    assert (
        await client.delete(f"/api/v1/answers/{answer['answer_id']}")
    ).status_code == 204
    assert (
        await client.delete(f"/api/v1/answers/{answer['answer_id']}")
    ).status_code == 404
    assert (
        await client.patch(
            f"/api/v1/answers/{answer['answer_id']}", json={"answer": "x"}
        )
    ).status_code == 404


async def test_asking_the_same_question_again_updates_it(
    isolated_db: Database, client: AsyncClient
) -> None:
    first = await client.post(
        "/api/v1/answers", json={"question": "Driving licence?", "answer": "Yes"}
    )
    again = await client.post(
        "/api/v1/answers", json={"question": "  driving   LICENCE? ", "answer": "No"}
    )
    assert again.json()["answer_id"] == first.json()["answer_id"]
    assert again.json()["answer"] == "No"
    listed = (await client.get("/api/v1/answers")).json()["items"]
    assert len(listed) == len(STANDARD_QUESTIONS) + 1


async def test_bulk_save_updates_by_key_and_keeps_the_rest(
    isolated_db: Database, client: AsyncClient
) -> None:
    response = await client.put(
        "/api/v1/answers",
        json={
            "items": [
                {
                    "key": "reason_for_leaving",
                    "question": "Why are you looking to leave your current role?",
                    "answer": "I want to build a platform from the start.",
                },
                {
                    "question": "Are you open to travel?",
                    "answer": "Up to a week a month",
                    "status": "draft",
                },
            ]
        },
    )
    assert response.status_code == 200
    items = response.json()["items"]
    assert len(items) == len(STANDARD_QUESTIONS) + 1
    by_key = {item["key"]: item for item in items if item["key"]}
    assert by_key["reason_for_leaving"]["answer"].startswith("I want to build")
    assert by_key["reason_for_leaving"]["status"] == "ready"
    assert by_key["about_yourself"]["status"] == "needs_input"
    assert items[-1]["question"] == "Are you open to travel?"
    assert items[-1]["status"] == "draft"


async def test_a_fact_about_the_user_saved_as_a_reusable_answer_goes_to_the_master_cv(
    isolated_db: Database, client: AsyncClient
) -> None:
    response = await client.put(
        "/api/v1/answers",
        json={
            "items": [
                {
                    "key": "notice_period",
                    "question": "What is your notice period, or when can you start?",
                    "answer": "Three months",
                },
                {
                    "key": "salary_expectation",
                    "question": "What are your salary expectations?",
                    "answer": "EUR 150,000",
                },
            ]
        },
    )
    items = response.json()["items"]
    # Notice period is a fact about the user: it is not kept in this list at all.
    assert "notice_period" not in {item["key"] for item in items}
    assert not any("notice period" in item["question"] for item in items)
    facts = {
        question["key"]: question
        for question in (await client.get("/api/v1/profile")).json()["questions"]
        if question["key"]
    }
    assert facts["notice_period"]["answer"] == "Three months"
    assert facts["notice_period"]["status"] == "answered"
    # Salary depends on the job: here it is only the user's own note, with no key.
    salary = next(item for item in items if item["answer"] == "EUR 150,000")
    assert salary["key"] is None


async def test_a_reusable_list_from_the_earlier_layout_is_sorted_into_its_new_places(
    isolated_db: Database, client: AsyncClient
) -> None:
    old = [
        ("salary_expectation", "What are your salary expectations?", "EUR 150,000"),
        ("current_compensation", "What is your current compensation?", "EUR 58,000"),
        ("notice_period", "What is your notice period, or when can you start?", ""),
        ("work_authorization", "Do you have the right to work?", ""),
        ("relocation", "Are you willing to relocate for the role?", ""),
        ("work_mode", "Do you prefer remote, hybrid or on-site work?", "Hybrid"),
        ("reason_for_leaving", "Why are you looking to leave your current role?", ""),
        (
            "management_experience",
            "Briefly describe your managerial experience.",
            "27 people",
        ),
        ("languages", "Which languages do you speak, and at what level?", ""),
        (None, "How many years of Go?", "Six"),
    ]
    await isolated_db.save_answers(
        None,
        [
            {
                "key": key,
                "question": question,
                "answer": answer,
                "status": "ready" if answer else "needs_input",
            }
            for key, question, answer in old
        ],
    )

    items = (await client.get("/api/v1/answers")).json()["items"]
    keys = [item["key"] for item in items]
    # What a recruiter asks in a call comes first, in asking order.
    assert keys[: len(STANDARD_QUESTIONS)] == [key for key, _ in STANDARD_QUESTIONS]
    by_key = {item["key"]: item for item in items if item["key"]}
    # An answer the user had written survives the move.
    assert by_key["management_experience"]["answer"] == "27 people"
    assert by_key["about_yourself"]["status"] == "needs_input"
    # Facts about the user left the list; empty per-job questions were dropped.
    for moved in ("current_compensation", "notice_period", "relocation", "work_mode"):
        assert moved not in keys
    assert "work_authorization" not in keys and "salary_expectation" not in keys
    own = [item for item in items if item["key"] is None]
    assert {(item["question"], item["answer"]) for item in own} == {
        ("How many years of Go?", "Six"),
        # An answered salary target is kept as the user's own note.
        ("What are your salary expectations?", "EUR 150,000"),
    }

    facts = {
        question["key"]: question
        for question in (await client.get("/api/v1/profile")).json()["questions"]
        if question["key"]
    }
    assert facts["current_compensation"]["answer"] == "EUR 58,000"
    assert facts["work_mode"]["answer"] == "Hybrid"
    assert facts["notice_period"]["status"] == "open"

    # It happens once: reading again changes nothing.
    again = (await client.get("/api/v1/answers")).json()["items"]
    assert [item["answer_id"] for item in again] == [
        item["answer_id"] for item in items
    ]


async def test_application_answers_are_separate_and_replaceable(
    isolated_db: Database, client: AsyncClient
) -> None:
    tailored = await _tailored(isolated_db)
    resume_id = tailored["resume_id"]
    first = (await client.get(f"/api/v1/answers?resume_id={resume_id}")).json()
    # A new application starts with what depends on the job and its country.
    assert [item["key"] for item in first["items"]] == [
        "salary_expectation",
        "work_authorization",
        "why_role",
        "why_fit",
    ]
    assert {item["status"] for item in first["items"]} == {"needs_input"}
    # The facts about the user are shown from the master CV, not asked again.
    assert [fact["key"] for fact in first["about_you"]] == [
        "current_compensation",
        "notice_period",
        "relocation",
        "work_mode",
        "languages",
    ]
    # Deleting one does not bring it back.
    why = next(item for item in first["items"] if item["key"] == "why_role")
    await client.delete(f"/api/v1/answers/{why['answer_id']}")
    assert (
        len(
            (await client.get(f"/api/v1/answers?resume_id={resume_id}")).json()["items"]
        )
        == 3
    )
    await client.put(
        "/api/v1/answers",
        json={
            "resume_id": resume_id,
            "items": [
                {"question": "Expected salary (EUR)?", "answer": "", "status": "draft"},
                {"question": "Why this role?", "answer": "It matches my work."},
            ],
        },
    )
    replaced = await client.put(
        "/api/v1/answers",
        json={
            "resume_id": resume_id,
            "replace": True,
            "items": [{"question": "Why this role?", "answer": "A better answer."}],
        },
    )
    items = replaced.json()["items"]
    assert [item["question"] for item in items] == ["Why this role?"]
    assert items[0]["answer"] == "A better answer."
    # The reusable answers are untouched by an application's answers.
    reusable = (await client.get("/api/v1/answers")).json()["items"]
    assert len(reusable) == len(STANDARD_QUESTIONS)


async def test_an_empty_answer_is_stored_as_needing_input(
    isolated_db: Database, client: AsyncClient
) -> None:
    tailored = await _tailored(isolated_db)
    saved = await client.put(
        "/api/v1/answers",
        json={
            "resume_id": tailored["resume_id"],
            "items": [
                {"question": "Expected salary (EUR)?", "answer": " ", "status": "ready"}
            ],
        },
    )
    assert saved.json()["items"][0]["status"] == "needs_input"


async def test_answers_for_a_missing_resume_are_refused(
    isolated_db: Database, client: AsyncClient
) -> None:
    assert (await client.get("/api/v1/answers?resume_id=nope")).status_code == 404
    assert (
        await client.put("/api/v1/answers", json={"resume_id": "nope", "items": []})
    ).status_code == 404
    assert (
        await client.post(
            "/api/v1/answers", json={"resume_id": "nope", "question": "Q?"}
        )
    ).status_code == 404


async def test_invalid_answers_are_rejected(
    isolated_db: Database, client: AsyncClient
) -> None:
    assert (
        await client.post("/api/v1/answers", json={"question": "   "})
    ).status_code == 422
    assert (
        await client.post("/api/v1/answers", json={"question": "Q?", "status": "done"})
    ).status_code == 422
    assert (
        await client.post("/api/v1/answers", json={"question": "Q?", "key": "Bad Key"})
    ).status_code == 422
    too_many = [{"question": f"Question {n}?"} for n in range(MAX_ANSWERS_PER_SCOPE)]
    assert (
        await client.put("/api/v1/answers", json={"items": too_many})
    ).status_code == 422
    assert len((await client.get("/api/v1/answers")).json()["items"]) == len(
        STANDARD_QUESTIONS
    )


async def test_deleting_a_resume_removes_its_answers_only(
    isolated_db: Database, client: AsyncClient
) -> None:
    tailored = await _tailored(isolated_db)
    await client.put(
        "/api/v1/answers",
        json={
            "resume_id": tailored["resume_id"],
            "items": [{"question": "Why this role?", "answer": "Because."}],
        },
    )
    await client.get("/api/v1/answers")
    await isolated_db.delete_resume(tailored["resume_id"])
    counts = await isolated_db.count_answers()
    assert set(counts) == {None}


async def test_reset_clears_every_answer(
    isolated_db: Database, client: AsyncClient
) -> None:
    await client.patch(
        f"/api/v1/answers/{(await client.get('/api/v1/answers')).json()['items'][0]['answer_id']}",
        json={"answer": "EUR 150,000"},
    )
    await isolated_db.reset_database()
    assert await isolated_db.count_answers() == {}


async def test_the_overview_lists_each_application_with_its_answers(
    isolated_db: Database, client: AsyncClient
) -> None:
    empty = (await client.get("/api/v1/overview")).json()
    assert empty["applications"] == []
    assert empty["max_master_resumes"] == MAX_MASTER_RESUMES
    assert empty["faq"] == {
        "total": len(STANDARD_QUESTIONS),
        "ready": 0,
        "draft": 0,
        "needs_input": len(STANDARD_QUESTIONS),
    }

    tailored = await _tailored(isolated_db)
    await client.put(
        "/api/v1/answers",
        json={
            "resume_id": tailored["resume_id"],
            "items": [
                {"question": "Salary?", "answer": "EUR 150k", "status": "draft"},
                {"question": "Why?", "answer": "Fit."},
                {"question": "Visa?"},
            ],
        },
    )
    overview = (await client.get("/api/v1/overview")).json()
    assert len(overview["applications"]) == 1
    application = overview["applications"][0]
    assert application["resume_id"] == tailored["resume_id"]
    assert application["title"] == "Platform Engineer @ Acme"
    assert application["company"] == "Acme"
    assert application["role"] == "Platform Engineer"
    assert application["country"] == "Germany"
    assert application["country_code"] == "DE"
    assert application["status"] == "saved"
    assert application["score"] == 81.5
    assert application["answers"] == {
        "total": 3,
        "ready": 1,
        "draft": 1,
        "needs_input": 1,
    }
    # The master resume is not an application.
    assert len(await isolated_db.list_resumes()) == 2


async def test_the_overview_reads_the_country_from_a_job_saved_with_a_location(
    isolated_db: Database, client: AsyncClient
) -> None:
    tailored = await _tailored(isolated_db, country=None)
    job_id = (await isolated_db.list_applications_overview())[0]["job_id"]
    await isolated_db.update_job(job_id, {"location": "Berlin, Germany"})
    application = (await client.get("/api/v1/overview")).json()["applications"][0]
    assert application["resume_id"] == tailored["resume_id"]
    assert application["country"] == "Germany"
    assert application["country_code"] == "DE"
    assert application["location"] == "Berlin, Germany"


async def test_the_countries_list_is_served_for_the_country_field(
    client: AsyncClient,
) -> None:
    countries = (await client.get("/api/v1/countries")).json()["countries"]
    by_name = {country["name"]: country for country in countries}
    assert by_name["Germany"]["page_size"] == "A4"
    assert by_name["United States"]["page_size"] == "LETTER"
    assert by_name["Germany"]["currency"] == "EUR"
    assert "aliases" not in by_name["Germany"]


async def test_status_reports_the_master_resume_limit(
    isolated_db: Database, client: AsyncClient
) -> None:
    status = (await client.get("/api/v1/status")).json()
    assert status["max_master_resumes"] == MAX_MASTER_RESUMES


async def test_an_application_reads_facts_about_the_user_from_the_master_cv(
    isolated_db: Database, client: AsyncClient
) -> None:
    tailored = await _tailored(isolated_db)
    resume_id = tailored["resume_id"]
    facts = {
        question["key"]: question
        for question in (await client.get("/api/v1/profile")).json()["questions"]
        if question["key"]
    }
    await client.patch(
        f"/api/v1/profile/questions/{facts['notice_period']['question_id']}",
        json={"answer": "Two months"},
    )
    # This application's form asked about relocation and notice in its own words.
    await client.put(
        "/api/v1/answers",
        json={
            "resume_id": resume_id,
            "items": [
                {
                    "key": "notice_period",
                    "question": "When can you start?",
                    "answer": "",
                },
                {
                    "key": "relocation",
                    "question": "Willing to move to Berlin?",
                    "answer": "",
                },
            ],
        },
    )
    listed = (await client.get(f"/api/v1/answers?resume_id={resume_id}")).json()
    by_key = {item["key"]: item for item in listed["items"]}
    # Answered once in the master CV, shown here as ready.
    assert by_key["notice_period"]["answer"] == "Two months"
    assert by_key["notice_period"]["status"] == "ready"
    assert by_key["notice_period"]["from_master"] is True
    # The master CV does not say it yet, so the application still waits.
    assert by_key["relocation"]["status"] == "needs_input"
    assert by_key["relocation"]["from_master"] is False
    # Facts the application's own list asks for are not listed a second time.
    assert [fact["key"] for fact in listed["about_you"]] == [
        "current_compensation",
        "work_mode",
        "languages",
    ]

    # An answer written for this job wins over the master CV's.
    await client.patch(
        f"/api/v1/answers/{by_key['notice_period']['answer_id']}",
        json={"answer": "Six weeks, negotiated for this role"},
    )
    again = (await client.get(f"/api/v1/answers?resume_id={resume_id}")).json()
    notice = next(item for item in again["items"] if item["key"] == "notice_period")
    assert notice["answer"].startswith("Six weeks") and notice["from_master"] is False


async def test_the_master_cv_is_not_an_application_and_gets_no_job_questions(
    isolated_db: Database, client: AsyncClient
) -> None:
    tailored = await _tailored(isolated_db)
    master = await isolated_db.get_master_resume()
    listed = (
        await client.get(f"/api/v1/answers?resume_id={master['resume_id']}")
    ).json()
    assert listed["items"] == []
    assert (await client.get("/api/v1/answers?resume_id=nope")).status_code == 404
    # The application made from it does.
    assert (
        len(
            (
                await client.get(f"/api/v1/answers?resume_id={tailored['resume_id']}")
            ).json()["items"]
        )
        == 4
    )


async def _application_from(
    db: Database, *, home: str | None, country: str | None
) -> str:
    """A tailored resume for a job in ``country``, by a user who lives in ``home``."""
    personal = {"name": "Ada Lovelace"}
    if home:
        personal["location"] = home
    master = await db.create_resume_atomic_master(
        content="master",
        title="Master",
        processed_data={"personalInfo": personal},
        processing_status="ready",
    )
    metadata = {"company": "Acme", "role": "Platform Engineer"}
    if country:
        metadata["country"] = country
    job = await db.create_job("Platform Engineer at Acme", metadata=metadata)
    tailored = await db.create_tailored_resume(
        request_id=f"req-{country}",
        original_resume_id=master["resume_id"],
        job_id=job["job_id"],
        resume_fields={
            "content": "{}",
            "content_type": "json",
            "is_master": False,
            "parent_id": master["resume_id"],
            "processing_status": "ready",
            "title": "Platform Engineer @ Acme",
        },
        improvements=[],
        ats_score=None,
    )
    return tailored["resume_id"]


async def _keys(client: AsyncClient, resume_id: str | None = None) -> list[str | None]:
    query = f"?resume_id={resume_id}" if resume_id else ""
    listed = (await client.get(f"/api/v1/answers{query}")).json()
    return [item["key"] for item in listed["items"]]


async def test_a_job_in_another_country_also_asks_why_the_user_wants_to_move(
    isolated_db: Database, client: AsyncClient
) -> None:
    abroad = await _application_from(
        isolated_db, home="Lisbon, Portugal", country="Germany"
    )
    # Beside the other question about the country.
    assert await _keys(client, abroad) == [
        "salary_expectation",
        "work_authorization",
        "why_country",
        "why_role",
        "why_fit",
    ]


@pytest.mark.parametrize(
    ("home", "country"),
    [
        ("Lisbon, Portugal", "Portugal"),  # the job is where the user lives
        ("Lisbon, Portugal", None),  # the posting names no country
        (None, "Ireland"),  # the master CV does not say where the user lives
    ],
)
async def test_nobody_is_asked_why_they_move_when_they_do_not(
    isolated_db: Database, client: AsyncClient, home: str | None, country: str | None
) -> None:
    resume_id = await _application_from(isolated_db, home=home, country=country)
    assert "why_country" not in await _keys(client, resume_id)


async def test_the_answers_say_when_their_writing_was_handed_to_the_agent(
    isolated_db: Database, client: AsyncClient
) -> None:
    resume_id = await _application_from(isolated_db, home=None, country="Germany")
    assert (await client.get("/api/v1/answers")).json()["agent_run"] is None

    task = await isolated_db.create_agent_task("write_answers", "reusable")
    run = (await client.get("/api/v1/answers")).json()["agent_run"]
    assert (run["run_id"], run["task"], run["status"]) == (
        task["task_id"],
        "write_answers",
        "queued",
    )
    # One application's answers are another task.
    assert (await client.get(f"/api/v1/answers?resume_id={resume_id}")).json()[
        "agent_run"
    ] is None
    own = await isolated_db.create_agent_task("write_answers", resume_id)
    assert (await client.get(f"/api/v1/answers?resume_id={resume_id}")).json()[
        "agent_run"
    ]["run_id"] == own["task_id"]
    assert (await client.get("/api/v1/answers")).json()["agent_run"]["run_id"] == task[
        "task_id"
    ]
