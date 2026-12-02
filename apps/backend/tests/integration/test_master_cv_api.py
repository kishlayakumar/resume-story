"""The master CV over HTTP: upload it, view it, and add to it by answering questions."""

import copy
import json
from collections.abc import AsyncIterator
from typing import Any
from unittest.mock import AsyncMock

import pytest
from httpx import ASGITransport, AsyncClient

from app.database import Database
from app.main import app
from app.mcp_server.tools.get_career_file import get_career_file
from app.mcp_server.tools.save_career_questions import save_career_questions
from app.pdf import PDFRenderError
from app.schemas.profile import ProfileQuestionItem
from app.services.master_cv import ANSWERS_HEADING

pytestmark = pytest.mark.integration

MASTER = b"""# Ada Lovelace - Master CV

**Working copy. Not for sending.**

## ROLES

Analytical Engines, London, Jan 2020 to Present. Ran the platform team of 9.

## OPEN QUESTIONS

1. **Orders handled.** Is 900 the count for a shift or for a day?
2. Awards or patents: anything?
"""


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as http:
        yield http


@pytest.fixture
def agent_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.routers.profile._agent_mode", lambda: True)


async def _upload(
    client: AsyncClient, content: bytes = MASTER, name: str = "master-cv.md"
) -> Any:
    return await client.post(
        "/api/v1/profile/master", files={"file": (name, content, "text/markdown")}
    )


async def test_there_is_no_master_cv_until_one_is_uploaded(
    isolated_db: Database, client: AsyncClient
) -> None:
    assert (await client.get("/api/v1/profile/master")).status_code == 404
    assert (await client.get("/api/v1/profile")).json()["master"] is None


async def test_uploading_a_markdown_file_makes_it_the_master_cv(
    isolated_db: Database, client: AsyncClient, agent_mode: None
) -> None:
    response = await _upload(client)
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["replaced"] is False
    assert result["master"]["title"] == "master cv"
    assert result["master"]["has_document"] is True
    # In agent mode nothing has read it into structured data yet.
    assert result["master"]["has_base"] is False
    # The document's own open questions become the pending questions.
    assert result["questions_added"] == 2

    master = (await client.get("/api/v1/profile/master")).json()
    assert master["content"].startswith("# Ada Lovelace - Master CV")
    assert "Ran the platform team of 9." in master["content"]
    assert master["characters"] == len(master["content"])

    profile = (await client.get("/api/v1/profile")).json()
    assert profile["master"]["resume_id"] == master["resume_id"]
    assert "content" not in profile["master"]
    asked = [q for q in profile["questions"] if q["topic"] == "Open questions"]
    assert [q["status"] for q in asked] == ["open", "open"]
    assert asked[0]["question"].startswith("Orders handled.")
    # The facts every recruiter asks for are master CV questions from the start.
    assert [q["key"] for q in profile["questions"] if q["topic"] == "About you"] == [
        "current_compensation",
        "notice_period",
        "relocation",
        "work_mode",
        "languages",
    ]

    stored = await isolated_db.get_master_resume()
    assert stored["is_master"] and stored["processing_status"] == "pending"
    assert stored["original_markdown"] == master["content"]


async def test_with_the_apps_own_model_the_first_upload_is_read_at_once(
    isolated_db: Database,
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
    sample_resume: dict[str, Any],
) -> None:
    monkeypatch.setattr("app.routers.profile._agent_mode", lambda: False)
    reader = AsyncMock(return_value=copy.deepcopy(sample_resume))
    monkeypatch.setattr("app.routers.profile.parse_resume_to_json", reader)
    result = (await _upload(client)).json()
    assert result["master"]["has_base"] is True
    assert (await isolated_db.get_master_resume())["processing_status"] == "ready"
    assert reader.await_count == 1


async def test_a_document_the_model_cannot_read_is_still_kept(
    isolated_db: Database, client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.routers.profile._agent_mode", lambda: False)
    monkeypatch.setattr(
        "app.routers.profile.parse_resume_to_json",
        AsyncMock(side_effect=RuntimeError("no model")),
    )
    result = (await _upload(client)).json()
    assert result["master"]["has_document"] is True
    assert result["master"]["has_base"] is False
    assert (await isolated_db.get_master_resume())["processing_status"] == "failed"


async def test_a_new_version_replaces_the_document_and_keeps_the_old_text(
    isolated_db: Database,
    client: AsyncClient,
    agent_mode: None,
    sample_resume: dict[str, Any],
) -> None:
    data = copy.deepcopy(sample_resume)
    existing = await isolated_db.create_resume_atomic_master(
        content=json.dumps(data),
        content_type="json",
        processed_data=data,
        processing_status="ready",
        original_markdown="# Old CV\n\nShort version from 2021.",
        title="My master",
        filename="old.pdf",
    )
    result = (await _upload(client)).json()
    assert result["replaced"] is True
    assert result["master"]["resume_id"] == existing["resume_id"]
    # Still one master, with its title and its structured data untouched.
    assert result["master"]["title"] == "My master"
    assert result["master"]["has_base"] is True
    stored = await isolated_db.get_master_resume()
    assert stored["processed_data"] == data
    assert stored["content_type"] == "json"
    assert stored["original_markdown"].startswith("# Ada Lovelace - Master CV")
    assert stored["filename"] == "master-cv.md"

    (kept,) = await isolated_db.list_profile_documents(with_content=True)
    assert kept["kind"] == "resume"
    assert kept["title"].startswith("Earlier master CV")
    assert kept["content"] == "# Old CV\n\nShort version from 2021."

    # Uploading the same file again keeps no second copy.
    again = (await _upload(client)).json()
    assert again["replaced"] is True and again["questions_added"] == 0
    assert len(await isolated_db.list_profile_documents()) == 1


async def test_answering_a_pending_question_adds_it_to_the_master_cv(
    isolated_db: Database, client: AsyncClient, agent_mode: None
) -> None:
    await _upload(client)
    question = (await client.get("/api/v1/profile")).json()["questions"][0]
    url = f"/api/v1/profile/questions/{question['question_id']}"

    await client.patch(url, json={"answer": "For a day, in all four depots."})
    document = (await client.get("/api/v1/profile/master")).json()["content"]
    assert ANSWERS_HEADING in document
    assert "For a day, in all four depots." in document
    # What the user wrote above is not rewritten.
    assert document.startswith(MASTER.decode().rstrip())

    await client.patch(url, json={"answer": "For a shift."})
    document = (await client.get("/api/v1/profile/master")).json()["content"]
    assert "For a shift." in document and "For a day" not in document
    assert document.count("Orders handled.") == 2  # the question, and its answer

    # Experience added from elsewhere in the app lands in the document too.
    await client.post(
        "/api/v1/profile/questions",
        json={
            "topic": "Go",
            "question": "Your experience with Go",
            "answer": "Two services.",
        },
    )
    document = (await client.get("/api/v1/profile/master")).json()["content"]
    # The topic is already in the question, so it is not said twice.
    assert "**Your experience with Go**" in document and "Two services." in document

    await client.patch(url, json={"answer": ""})
    document = (await client.get("/api/v1/profile/master")).json()["content"]
    assert "For a shift." not in document and "Two services." in document

    await client.delete(url)
    go = next(
        q
        for q in (await client.get("/api/v1/profile")).json()["questions"]
        if q["topic"] == "Go"
    )
    await client.delete(f"/api/v1/profile/questions/{go['question_id']}")
    document = (await client.get("/api/v1/profile/master")).json()["content"]
    assert ANSWERS_HEADING not in document


async def test_answers_given_earlier_are_carried_into_a_new_version(
    isolated_db: Database, client: AsyncClient, agent_mode: None
) -> None:
    await _upload(client)
    question = (await client.get("/api/v1/profile")).json()["questions"][0]
    await client.patch(
        f"/api/v1/profile/questions/{question['question_id']}",
        json={"answer": "For a day."},
    )
    newer = MASTER.replace(b"team of 9", b"team of 30")
    result = (await _upload(client, newer)).json()
    assert result["questions_added"] == 0
    document = (await client.get("/api/v1/profile/master")).json()["content"]
    assert "team of 30" in document and "For a day." in document
    # The copy kept of the earlier version is the user's text, without the answers.
    (kept,) = await isolated_db.list_profile_documents(with_content=True)
    assert "team of 9" in kept["content"] and ANSWERS_HEADING not in kept["content"]


@pytest.mark.parametrize(
    ("name", "content"),
    [("photo.png", b"\x89PNG"), ("empty.md", b""), ("blank.txt", b"   \n")],
)
async def test_files_that_hold_no_readable_cv_are_refused(
    isolated_db: Database,
    client: AsyncClient,
    agent_mode: None,
    name: str,
    content: bytes,
) -> None:
    response = await _upload(client, content, name)
    assert response.status_code == 422
    assert await isolated_db.get_master_resume() is None


async def test_the_agent_reads_the_master_cv_and_its_answers_land_in_it(
    isolated_db: Database, client: AsyncClient, agent_mode: None
) -> None:
    assert (await get_career_file())["master_cv"] is None
    await _upload(client)
    career = await get_career_file()
    assert career["master_cv"]["has_base"] is False
    assert "Ran the platform team of 9." in career["master_cv"]["content"]

    await save_career_questions(
        [
            ProfileQuestionItem(
                topic="Delivery",
                question="What did you own in the warehouse move?",
                answer="The floor plan.",
            )
        ]
    )
    content = (await get_career_file())["master_cv"]["content"]
    assert "**Delivery: What did you own in the warehouse move?**" in content
    assert "The floor plan." in content


FACTS = b"""# Ada Lovelace - Master CV

## TOOLS

**Languages:** TypeScript, Kotlin, SQL.

## ABOUT ME

- Notice period: 1 month.
- Languages: English (native), Italian (learning).
"""


async def test_facts_the_document_states_answer_their_questions_without_being_written_twice(
    isolated_db: Database, client: AsyncClient, agent_mode: None
) -> None:
    await _upload(client, FACTS)
    facts = {
        q["key"]: q
        for q in (await client.get("/api/v1/profile")).json()["questions"]
        if q["key"]
    }
    assert facts["notice_period"]["answer"] == "1 month"
    assert facts["notice_period"]["source"] == "document"
    # Spoken languages, not the programming languages listed under the stack.
    assert facts["languages"]["answer"] == "English (native), Italian (learning)"
    assert facts["current_compensation"]["status"] == "open"
    # The document already says it, so nothing is added under "Added answers".
    document = (await client.get("/api/v1/profile/master")).json()["content"]
    assert ANSWERS_HEADING not in document

    # Changing one in the app makes it the user's answer, written into the document.
    url = f"/api/v1/profile/questions/{facts['notice_period']['question_id']}"
    edited = (await client.patch(url, json={"answer": "Six weeks"})).json()
    assert edited["source"] == "standard"
    document = (await client.get("/api/v1/profile/master")).json()["content"]
    assert ANSWERS_HEADING in document and "Six weeks" in document

    # A new version of the document updates what came from the document, not what was typed.
    newer = FACTS.replace(b"Italian (learning)", b"Italian (B1)")
    newer = newer.replace(b"Notice period: 1 month.", b"Notice period: 3 months.")
    await _upload(client, newer)
    facts = {
        q["key"]: q
        for q in (await client.get("/api/v1/profile")).json()["questions"]
        if q["key"]
    }
    assert facts["languages"]["answer"] == "English (native), Italian (B1)"
    assert facts["notice_period"]["answer"] == "Six weeks"


async def test_the_master_cv_downloads_as_a_plain_pdf(
    isolated_db: Database,
    client: AsyncClient,
    agent_mode: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    render = AsyncMock(return_value=b"%PDF-1.7 master")
    monkeypatch.setattr("app.routers.profile.render_resume_pdf", render)
    await _upload(client)

    response = await client.get("/api/v1/profile/master/pdf")
    assert response.status_code == 200, response.text
    assert response.content == b"%PDF-1.7 master"
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"] == (
        'attachment; filename="master-cv.pdf"'
    )

    # It is the document's own print page, with the same margin on every page.
    (url, page_size), options = render.await_args.args, render.await_args.kwargs
    assert url.endswith("/print/master")
    assert page_size == "A4"
    assert ".master-cv-print" in options["selector"]
    assert "[data-print-error]" in options["selector"]
    assert options["margins"] == {"top": 18, "right": 18, "bottom": 18, "left": 18}

    await client.get("/api/v1/profile/master/pdf", params={"pageSize": "LETTER"})
    assert render.await_args.args[1] == "LETTER"
    refused = await client.get("/api/v1/profile/master/pdf", params={"pageSize": "A3"})
    assert refused.status_code == 422


async def test_there_is_no_pdf_without_a_master_cv_document(
    isolated_db: Database, client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    render = AsyncMock(return_value=b"%PDF")
    monkeypatch.setattr("app.routers.profile.render_resume_pdf", render)

    response = await client.get("/api/v1/profile/master/pdf")
    assert response.status_code == 404
    render.assert_not_awaited()


async def test_a_pdf_that_cannot_be_rendered_says_why(
    isolated_db: Database,
    client: AsyncClient,
    agent_mode: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "app.routers.profile.render_resume_pdf",
        AsyncMock(side_effect=PDFRenderError("The print page failed to load.")),
    )
    await _upload(client)

    response = await client.get("/api/v1/profile/master/pdf")
    assert response.status_code == 503
    assert response.json()["detail"] == "The print page failed to load."
