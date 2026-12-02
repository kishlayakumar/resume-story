"""The job-search flow over HTTP: save a job, read its fit, paste replies, learn from rejections."""

import copy
import json
from collections.abc import AsyncIterator
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient

from app.database import Database
from app.main import app
from app.routers.resumes import _hash_job_content
from app.schemas.profile import MAX_QUESTIONS

pytestmark = pytest.mark.integration

POSTING = (
    "Wir suchen eine Person, die mit dem Team an der Plattform arbeitet und für "
    "die Kunden in der Stadt da ist, und wir bieten dir ein gutes Umfeld für "
    "deine Arbeit mit Python und Kubernetes."
)
KEYWORDS: dict[str, Any] = {
    "role": "Platform Engineer",
    "required_skills": ["Python", "Kubernetes", "Go"],
    "preferred_skills": ["Rust"],
    "keywords": [],
}


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as http:
        yield http


async def _master(db: Database, sample_resume: dict[str, Any]) -> dict[str, Any]:
    data = copy.deepcopy(sample_resume)
    data["additional"]["technicalSkills"] = ["Python", "Kubernetes"]
    return await db.create_resume_atomic_master(
        content=json.dumps(data),
        content_type="json",
        processed_data=data,
        title="Master",
    )


async def _saved(client: AsyncClient, **extra: Any) -> dict[str, Any]:
    response = await client.post(
        "/api/v1/applications",
        json={
            "job_description": POSTING,
            "company": "Acme",
            "role": "Platform Engineer",
            "status": "saved",
            "country": "de",
            "location": "Berlin",
            "source_url": "https://jobs.example.com/1",
            **extra,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


async def _tailor(db: Database, master_id: str, job_id: str) -> dict[str, Any]:
    return await db.create_tailored_resume(
        request_id="req-1",
        original_resume_id=master_id,
        job_id=job_id,
        resume_fields={
            "content": "{}",
            "content_type": "json",
            "is_master": False,
            "parent_id": master_id,
            "processing_status": "ready",
            "title": "Platform Engineer @ Acme",
            "cover_letter": "Dear Hiring Manager",
        },
        improvements=[],
        ats_score={"score": {"overall_score": 81.5}, "calculated_at": "2026-01-01"},
    )


async def test_saving_a_job_needs_no_resume_and_keeps_country_link_and_language(
    isolated_db: Database, client: AsyncClient, sample_resume: dict[str, Any]
) -> None:
    master = await _master(isolated_db, sample_resume)
    card = await _saved(client)
    assert card["status"] == "saved"
    # The card holds the master CV until a resume is written for the job.
    assert card["resume_id"] == master["resume_id"]
    assert card["applied_at"] is None

    detail = (await client.get(f"/api/v1/applications/{card['application_id']}")).json()
    assert detail["has_resume"] is False
    assert detail["job"]["country"] == "Germany"
    assert detail["job"]["country_code"] == "DE"
    assert detail["job"]["location"] == "Berlin"
    assert detail["job"]["source_url"] == "https://jobs.example.com/1"
    assert detail["job"]["language"] == "de"
    assert detail["job"]["language_name"] == "German"
    assert detail["job"]["has_keywords"] is False
    assert detail["fit"]["available"] is False
    assert detail["cover_letter"] is None


async def test_the_page_shows_the_fit_the_agent_judged(
    isolated_db: Database, client: AsyncClient, sample_resume: dict[str, Any]
) -> None:
    await _master(isolated_db, sample_resume)
    card = await _saved(client)
    path = f"/api/v1/applications/{card['application_id']}"
    await isolated_db.update_job(
        card["job_id"],
        {"job_keywords": KEYWORDS, "job_keywords_hash": _hash_job_content(POSTING)},
    )
    word_match = (await client.get(path)).json()["fit"]
    assert word_match["available"] is True and word_match["judged"] is False

    await isolated_db.update_job(
        card["job_id"],
        {
            "fit_assessment": {
                "resume_id": "master",
                "judged_at": "2026-11-30T10:00:00+00:00",
                "requirements": [
                    {
                        "requirement": "Container platforms",
                        "kind": "required",
                        "verdict": "shown",
                        "evidence": "Kubernetes",
                        "note": None,
                    },
                    {
                        "requirement": "Systems programming",
                        "kind": "preferred",
                        "verdict": "partly",
                        "evidence": "Python",
                        "note": "Python, not a systems language.",
                    },
                    {
                        "requirement": "German at C1",
                        "kind": "required",
                        "verdict": "missing",
                        "evidence": None,
                        "note": None,
                    },
                ],
            }
        },
    )
    fit = (await client.get(path)).json()["fit"]
    assert fit["judged"] is True
    assert fit["judged_at"] == "2026-11-30T10:00:00+00:00"
    assert fit["match_percentage"] == 50.0
    assert fit["required_percentage"] == 50.0
    assert fit["total"] == 3
    assert fit["strong"][0] == {
        "keyword": "Container platforms",
        "kind": "required",
        "evidence": "Kubernetes",
        "note": None,
    }
    assert fit["partly"][0]["note"] == "Python, not a systems language."
    assert [term["keyword"] for term in fit["gaps"]] == ["German at C1"]


async def test_the_builder_is_told_which_layout_fits_and_how_long_it_may_be(
    isolated_db: Database, client: AsyncClient, sample_resume: dict[str, Any]
) -> None:
    master = await _master(isolated_db, sample_resume)
    card = await _saved(client)
    tailored = await _tailor(isolated_db, master["resume_id"], card["job_id"])

    advice = (
        await client.get(f"/api/v1/resumes/{tailored['resume_id']}/layout")
    ).json()
    # The job is in Germany: one column, A4, two pages.
    assert advice["tailored"] is True
    assert advice["template"] == "swiss-single"
    assert advice["offered"][0] == "swiss-single" and len(advice["offered"]) == 4
    assert (advice["country"], advice["page_size"]) == ("Germany", "A4")
    assert advice["max_pages"] == 2

    # The master CV is not written for a job: a layout, and no limit.
    own = (await client.get(f"/api/v1/resumes/{master['resume_id']}/layout")).json()
    assert own["tailored"] is False and own["max_pages"] is None
    assert own["template"] == "swiss-single" and own["country"] is None

    missing = await client.get("/api/v1/resumes/nope/layout")
    assert missing.status_code == 404


async def test_the_page_limit_is_judged_on_the_real_pdf(
    isolated_db: Database,
    client: AsyncClient,
    sample_resume: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The builder's preview counted three pages for a resume whose PDF was two."""
    from unittest.mock import AsyncMock

    from tests.ats_fixtures import render
    from tests.unit.test_page_fit import _pdf

    master = await _master(isolated_db, sample_resume)
    path = f"/api/v1/resumes/{master['resume_id']}/pages"
    rendered = AsyncMock(return_value=render("single-column"))
    monkeypatch.setattr("app.routers.resumes.render_resume_pdf", rendered)

    measured = await client.post(
        path,
        json={"template": "swiss-two-column", "pageSize": "LETTER", "marginTop": 8},
    )
    assert measured.status_code == 200, measured.text
    assert measured.json() == {"page_count": 1, "page_fills": [0.99]}
    # It rendered the formatting it was asked about, not the saved one.
    url, paper = rendered.await_args.args
    assert "template=swiss-two-column" in url and paper == "LETTER"
    assert rendered.await_args.kwargs["margins"]["top"] == 8

    rendered.return_value = _pdf(3)
    assert (await client.post(path, json={})).json()["page_count"] == 3

    assert (await client.post("/api/v1/resumes/nope/pages", json={})).status_code == 404
    # A formatting the print page cannot draw is refused, not guessed at.
    assert (await client.post(path, json={"template": "comic"})).status_code == 422


async def test_saving_a_job_without_a_master_cv_is_refused(
    isolated_db: Database, client: AsyncClient
) -> None:
    response = await client.post(
        "/api/v1/applications", json={"job_description": POSTING, "status": "saved"}
    )
    assert response.status_code == 400
    assert "master CV" in response.json()["detail"]


async def test_the_fit_report_appears_once_the_job_has_requirements(
    isolated_db: Database, client: AsyncClient, sample_resume: dict[str, Any]
) -> None:
    await _master(isolated_db, sample_resume)
    card = await _saved(client)
    await isolated_db.update_job(
        card["job_id"],
        {"job_keywords": KEYWORDS, "job_keywords_hash": _hash_job_content(POSTING)},
    )
    fit = (await client.get(f"/api/v1/applications/{card['application_id']}")).json()[
        "fit"
    ]
    assert fit["available"] is True
    assert [term["keyword"] for term in fit["strong"]] == ["Python", "Kubernetes"]
    assert [(term["keyword"], term["kind"]) for term in fit["gaps"]] == [
        ("Go", "required"),
        ("Rust", "preferred"),
    ]
    assert fit["match_percentage"] == 50.0


async def test_a_tailored_resume_takes_over_the_saved_card_and_moves_it_to_applied(
    isolated_db: Database, client: AsyncClient, sample_resume: dict[str, Any]
) -> None:
    master = await _master(isolated_db, sample_resume)
    card = await _saved(client)
    tailored = await _tailor(isolated_db, master["resume_id"], card["job_id"])
    claimed = await isolated_db.create_application(
        job_id=card["job_id"],
        resume_id=tailored["resume_id"],
        master_resume_id=master["resume_id"],
        status="applied",
    )
    # One card for the job, not two.
    assert claimed["application_id"] == card["application_id"]
    assert claimed["resume_id"] == tailored["resume_id"]
    assert claimed["status"] == "applied"
    assert claimed["applied_at"] is not None
    assert len(await isolated_db.list_applications_for_job(card["job_id"])) == 1

    detail = (await client.get(f"/api/v1/applications/{card['application_id']}")).json()
    assert detail["has_resume"] is True
    assert detail["resume_title"] == "Platform Engineer @ Acme"
    assert detail["cover_letter"] == "Dear Hiring Manager"
    assert detail["score"] == 81.5
    assert [
        (e["kind"], e["from_status"], e["to_status"]) for e in detail["events"]
    ] == [("status", "saved", "applied")]

    overview = (await client.get("/api/v1/overview")).json()["applications"]
    assert [item["resume_id"] for item in overview] == [tailored["resume_id"]]


async def test_a_saved_job_is_listed_on_the_home_page_without_a_resume(
    isolated_db: Database, client: AsyncClient, sample_resume: dict[str, Any]
) -> None:
    await _master(isolated_db, sample_resume)
    card = await _saved(client)
    # A reusable answer must not be counted as this application's.
    await client.get("/api/v1/answers")
    (item,) = (await client.get("/api/v1/overview")).json()["applications"]
    assert item["application_id"] == card["application_id"]
    assert item["resume_id"] is None
    assert item["status"] == "saved"
    assert item["country_code"] == "DE"
    assert item["language"] == "de"
    assert item["answers"]["total"] == 0


async def test_pasting_a_rejection_moves_the_card_and_records_why(
    isolated_db: Database, client: AsyncClient, sample_resume: dict[str, Any]
) -> None:
    await _master(isolated_db, sample_resume)
    card = await _saved(client, status="applied")
    url = f"/api/v1/applications/{card['application_id']}"
    result = (
        await client.post(
            f"{url}/events",
            json={
                "body": "Hi Ada. We regret to inform you that we chose another candidate."
            },
        )
    ).json()
    assert result["moved"] is True
    assert result["previous_status"] == "applied"
    assert result["signal"] == "rejection"
    assert result["application"]["status"] == "rejected"
    # Nobody had answered before, so it ended on the resume.
    assert result["application"]["rejection_stage"] == "resume"
    assert "regret to inform" in result["application"]["rejection_reason"]
    assert result["event"]["kind"] == "reply"

    events = (await client.get(url)).json()["events"]
    assert [event["kind"] for event in events] == ["reply", "status"]


async def test_an_invitation_moves_to_interview_and_a_note_moves_nothing(
    isolated_db: Database, client: AsyncClient, sample_resume: dict[str, Any]
) -> None:
    await _master(isolated_db, sample_resume)
    card = await _saved(client, status="applied")
    url = f"/api/v1/applications/{card['application_id']}/events"
    invited = (
        await client.post(
            url, json={"body": "We would like to invite you to an interview on Monday."}
        )
    ).json()
    assert invited["application"]["status"] == "interview"

    # The same words written as the user's own note are only a note.
    note = (
        await client.post(
            url,
            json={"body": "We regret to inform you... is what I fear.", "kind": "note"},
        )
    ).json()
    assert note["moved"] is False
    assert note["event"]["kind"] == "note"
    assert note["signal"] is None
    assert note["application"]["status"] == "interview"

    plain = (await client.post(url, json={"body": "Sam was friendly."})).json()
    assert plain["event"]["kind"] == "note"
    assert plain["moved"] is False


async def test_an_unsure_reply_suggests_a_column_and_leaves_the_card(
    isolated_db: Database, client: AsyncClient, sample_resume: dict[str, Any]
) -> None:
    await _master(isolated_db, sample_resume)
    card = await _saved(client, status="applied")
    result = (
        await client.post(
            f"/api/v1/applications/{card['application_id']}/events",
            json={"body": "Unfortunately the 3pm slot is taken."},
        )
    ).json()
    assert result["moved"] is False
    assert result["suggested_status"] == "rejected"
    assert result["application"]["status"] == "applied"


async def test_events_validate_and_can_be_removed(
    isolated_db: Database, client: AsyncClient, sample_resume: dict[str, Any]
) -> None:
    await _master(isolated_db, sample_resume)
    card = await _saved(client)
    url = f"/api/v1/applications/{card['application_id']}/events"
    assert (await client.post(url, json={"body": "   "})).status_code == 422
    assert (
        await client.post("/api/v1/applications/nope/events", json={"body": "x"})
    ).status_code == 404
    event = (await client.post(url, json={"body": "Call Sam on Friday."})).json()[
        "event"
    ]
    assert (await client.delete(f"{url}/{event['event_id']}")).status_code == 200
    assert (await client.delete(f"{url}/{event['event_id']}")).status_code == 404
    # Deleting the card deletes its timeline.
    await client.post(url, json={"body": "A note."})
    await client.delete(f"/api/v1/applications/{card['application_id']}")
    assert await isolated_db.list_application_events(card["application_id"]) == []


async def test_moving_a_card_to_rejected_by_hand_records_the_stage(
    isolated_db: Database, client: AsyncClient, sample_resume: dict[str, Any]
) -> None:
    await _master(isolated_db, sample_resume)
    card = await _saved(client, status="interview")
    url = f"/api/v1/applications/{card['application_id']}"
    moved = (await client.patch(url, json={"status": "rejected"})).json()
    assert moved["rejection_stage"] == "interview"
    saved = (
        await client.patch(
            url,
            json={
                "rejection_stage": "offer",
                "rejection_reason": "Salary gap",
                "lessons": "State the range in the first call.",
            },
        )
    ).json()
    assert saved["rejection_stage"] == "offer"
    assert saved["lessons"] == "State the range in the first call."
    assert (
        await client.patch(url, json={"rejection_stage": "lunch"})
    ).status_code == 422


async def test_a_translation_is_stored_with_the_posting(
    isolated_db: Database, client: AsyncClient, sample_resume: dict[str, Any]
) -> None:
    await _master(isolated_db, sample_resume)
    card = await _saved(client)
    detail = (
        await client.put(
            f"/api/v1/applications/{card['application_id']}/translation",
            json={"translation": "We are looking for a person...", "language": "DE"},
        )
    ).json()
    assert detail["job"]["translation"] == "We are looking for a person..."
    assert detail["job"]["language"] == "de"
    # The original text is untouched.
    assert detail["job"]["content"] == POSTING


async def test_insights_count_replies_stages_and_repeated_gaps(
    isolated_db: Database, client: AsyncClient, sample_resume: dict[str, Any]
) -> None:
    await _master(isolated_db, sample_resume)
    cards = [
        await _saved(client, status=status)
        for status in ("saved", "applied", "interview", "applied", "applied")
    ]
    for card in cards:
        await isolated_db.update_job(
            card["job_id"],
            {"job_keywords": KEYWORDS, "job_keywords_hash": _hash_job_content(POSTING)},
        )
    for card in cards[3:]:
        await client.patch(
            f"/api/v1/applications/{card['application_id']}",
            json={"status": "rejected", "lessons": "Lead with the Go project."},
        )
    insights = (await client.get("/api/v1/insights")).json()
    assert insights["total"] == 5
    assert insights["sent"] == 4
    # One interview answered; the two rejections came with no reply from a person.
    assert insights["replies"] == 1
    assert insights["reply_rate"] == 25.0
    assert insights["rejections_by_stage"] == {"resume": 2}
    assert insights["focus"] == "resume"
    assert insights["top_gaps"][0] == {"keyword": "Go", "count": 5}
    assert len(insights["lessons"]) == 2
    assert insights["lessons"][0]["lessons"] == "Lead with the Go project."


async def test_reading_a_link_refuses_private_addresses(client: AsyncClient) -> None:
    response = await client.post(
        "/api/v1/jobs/fetch", json={"url": "http://127.0.0.1:8000/api/v1/status"}
    )
    assert response.status_code == 422
    assert "public web pages" in response.json()["detail"]


async def test_the_career_file_holds_documents_and_questions(
    isolated_db: Database, client: AsyncClient
) -> None:
    empty = (await client.get("/api/v1/profile")).json()
    # Only the five facts about the user, asked once, are there before anything is added.
    assert empty["counts"] == {
        "documents": 0,
        "questions": 5,
        "open": 5,
        "answered": 0,
        "merged": 0,
    }

    uploaded = (
        await client.post(
            "/api/v1/profile/documents",
            data={"kind": "cover_letter"},
            files=[
                (
                    "files",
                    ("letter.txt", b"Dear team, I ran security at Acme.", "text/plain"),
                ),
                ("files", ("photo.png", b"\x89PNG", "image/png")),
                ("files", ("empty.md", b"", "text/markdown")),
            ],
        )
    ).json()
    assert [doc["title"] for doc in uploaded["added"]] == ["letter"]
    assert uploaded["added"][0]["kind"] == "cover_letter"
    assert {item["filename"] for item in uploaded["failed"]} == {
        "photo.png",
        "empty.md",
    }

    note = (
        await client.post(
            "/api/v1/profile/documents/text",
            json={"kind": "notes", "content": "# Security work\nRan the SOC 2 audit."},
        )
    ).json()
    assert note["title"] == "Security work"
    full = (await client.get(f"/api/v1/profile/documents/{note['document_id']}")).json()
    assert full["content"].endswith("Ran the SOC 2 audit.")
    # The list carries no document text.
    listed = (await client.get("/api/v1/profile")).json()
    assert "content" not in listed["documents"][0]
    assert listed["counts"]["documents"] == 2

    question = (
        await client.post(
            "/api/v1/profile/questions",
            json={
                "topic": "Security",
                "question": "What did you do on the security side?",
            },
        )
    ).json()
    assert question["status"] == "open"
    url = f"/api/v1/profile/questions/{question['question_id']}"
    answered = (await client.patch(url, json={"answer": " Led the audit. "})).json()
    assert (answered["answer"], answered["status"]) == ("Led the audit.", "answered")
    assert (await client.patch(url, json={"answer": ""})).json()["status"] == "open"
    assert (await client.patch(url, json={"status": "skipped"})).json()[
        "status"
    ] == "skipped"

    # Experience added from a gap arrives answered and remembers its job.
    gap = (
        await client.post(
            "/api/v1/profile/questions",
            json={
                "topic": "Go",
                "question": "Your experience with Go",
                "answer": "Two services in production.",
                "source": "gap",
                "job_id": "job-1",
            },
        )
    ).json()
    assert (gap["status"], gap["source"], gap["job_id"]) == ("answered", "gap", "job-1")
    counts = (await client.get("/api/v1/profile")).json()["counts"]
    assert (counts["questions"], counts["answered"]) == (7, 1)

    assert (await client.delete(url)).status_code == 204
    assert (await client.delete(url)).status_code == 404
    assert (
        await client.delete(f"/api/v1/profile/documents/{note['document_id']}")
    ).status_code == 204


async def test_the_career_file_stops_at_its_question_limit(
    isolated_db: Database, client: AsyncClient
) -> None:
    await isolated_db.save_profile_questions(
        [{"question": f"Question {i}?"} for i in range(MAX_QUESTIONS)],
        limit=MAX_QUESTIONS,
    )
    response = await client.post(
        "/api/v1/profile/questions", json={"question": "One more?"}
    )
    assert response.status_code == 409
