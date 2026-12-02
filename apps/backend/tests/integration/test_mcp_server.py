"""MCP server: deterministic tools over an in-memory client, plus stdio hygiene."""

import copy
import importlib
import json
import os
import subprocess
import sys
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock
from urllib.parse import parse_qs, urlsplit

import pytest
from docx import Document
from httpx import ASGITransport, AsyncClient
from mcp import Client
from sqlalchemy import select

from app.config import settings
from app.database import MAX_MASTER_RESUMES, Database, DatabaseBusyError
from app.main import app
from app.mcp_server import tools
from app.mcp_server.server import INSTRUCTIONS, build_server
from app.models import Job
from app.pdf import PDFRenderError
from app.routers import resumes as resumes_router
from app.routers.resumes import _hash_job_content
from app.services import ats_parse
from app.services.ats_parse.extract import ExtractedDocument
from tests.ats_fixtures import john_doe, render
from tests.unit.test_page_fit import _pdf

pytestmark = pytest.mark.integration

export_module = importlib.import_module("app.mcp_server.tools.export_resume_pdf")
shared_module = importlib.import_module("app.mcp_server.tools._shared")
roundtrip_module = importlib.import_module("app.services.ats_parse.roundtrip")

EXPECTED_TOOLS = {
    "get_status",
    "get_resume_schema",
    "list_resumes",
    "get_resume",
    "get_job",
    "get_resume_job",
    "extract_document_text",
    "validate_tailored_resume",
    "score_resume",
    "parse_check_file",
    "parse_check_resume",
    "verify_resume",
    "list_applications",
    "create_master_resume",
    "update_resume",
    "set_resume_title",
    "set_cover_letter",
    "set_outreach_message",
    "set_default_master",
    "add_job",
    "set_job_keywords",
    "save_tailored_resume",
    "tailor_and_verify",
    "recalculate_ats_score",
    "export_resume_pdf",
    "create_application",
    "update_application",
    "get_country_guide",
    "get_answers",
    "save_answers",
    "get_career_file",
    "add_career_document",
    "save_career_questions",
    "get_job_fit",
    "set_job_fit",
    "set_job_translation",
    "fetch_job_posting",
    "add_application_event",
    "get_application",
    "set_interview_prep",
    "get_insights",
    "wait_for_task",
    "complete_agent_task",
    "get_agent_task",
}


@asynccontextmanager
async def connect() -> AsyncIterator[Client]:
    async with Client(build_server()) as client:
        yield client


async def call(client: Client, name: str, args: dict[str, Any] | None = None) -> Any:
    result = await client.call_tool(name, args or {})
    assert not result.is_error, result.content
    return result.structured_content


async def call_error(client: Client, name: str, args: dict[str, Any]) -> str:
    result = await client.call_tool(name, args)
    assert result.is_error
    return " ".join(getattr(block, "text", "") for block in result.content)


async def _master(client: Client, resume: dict[str, Any]) -> dict[str, Any]:
    created = await call(client, "create_master_resume", {"resume_data": resume})
    return await call(client, "get_resume", {"resume_id": created["resume_id"]})


async def _job(client: Client, description: str, keywords: dict[str, Any]) -> str:
    job = await call(
        client,
        "add_job",
        {
            "job_description": description,
            "keywords": {**keywords, "company": "TechCorp"},
        },
    )
    return job["job_id"]


async def test_exposes_exactly_the_deterministic_tool_set() -> None:
    async with connect() as mcp:
        listed = await mcp.list_tools()
        names = {tool.name for tool in listed.tools}
        assert names == EXPECTED_TOOLS
        assert not any(
            word in n for n in names for word in ("delete", "config", "reset")
        )
        read_only = {t.name for t in listed.tools if t.annotations.read_only_hint}
        assert read_only == {
            fn.__name__ for fn in (*tools.READ_ONLY_TOOLS, *tools.WEB_TOOLS)
        }
        # Only the page reader leaves this machine.
        open_world = {t.name for t in listed.tools if t.annotations.open_world_hint}
        assert open_world == {fn.__name__ for fn in tools.WEB_TOOLS}


async def test_overwrite_capable_tools_are_marked_destructive_and_disclosed() -> None:
    async with connect() as mcp:
        listed = (await mcp.list_tools()).tools
    destructive = {t.name for t in listed if t.annotations.destructive_hint}
    assert destructive == {
        "update_resume",
        "set_resume_title",
        "set_cover_letter",
        "set_outreach_message",
        "set_default_master",
        "set_job_keywords",
        "set_job_fit",
        "export_resume_pdf",
        "update_application",
        "save_answers",
        "save_career_questions",
        "set_job_translation",
        "set_interview_prep",
    }
    additive = {
        t.name
        for t in listed
        if t.annotations.destructive_hint is False and not t.annotations.read_only_hint
    }
    assert additive == {fn.__name__ for fn in tools.ADDITIVE_TOOLS}
    assert "Nothing here deletes data" not in INSTRUCTIONS
    for name in ("update_resume", "export_resume_pdf"):
        assert name in INSTRUCTIONS
    assert "overwrite" in INSTRUCTIONS


async def test_master_round_trip_is_visible_to_the_web_api(
    sample_resume: dict[str, Any],
) -> None:
    async with connect() as mcp:
        master = await _master(mcp, sample_resume)
        assert master["is_master"] and master["is_default_master"]
        assert master["title"] == "Jane Doe Master Resume"
        assert master["resume_data"]["sectionMeta"], "defaults filled for new resumes"

        edited = copy.deepcopy(master["resume_data"])
        edited["summary"] = "Python API engineer."
        await call(
            mcp,
            "update_resume",
            {"resume_id": master["resume_id"], "resume_data": edited},
        )

        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://t"
        ) as c:
            res = await c.get(
                "/api/v1/resumes", params={"resume_id": master["resume_id"]}
            )
        assert (
            res.json()["data"]["processed_resume"]["summary"] == "Python API engineer."
        )


async def test_get_resume_survives_stored_data_that_breaks_the_schema(
    isolated_db: Database, sample_resume: dict[str, Any]
) -> None:
    async with connect() as mcp:
        master = await _master(mcp, sample_resume)
        await isolated_db.update_resume(
            master["resume_id"],
            {
                "processed_data": {"workExperience": "legacy text"},
                "cover_letter": "Dear team",
            },
        )
        result = await call(mcp, "get_resume", {"resume_id": master["resume_id"]})
    assert result["resume_data"] == {"workExperience": "legacy text"}
    assert "update_resume" in result["resume_data_error"]
    assert result["cover_letter"] == "Dear team"
    assert "source_markdown" in result


@pytest.mark.parametrize("tool", ["verify_resume", "parse_check_resume"])
async def test_render_checks_map_invalid_stored_data_to_a_stable_error(
    tool: str,
    isolated_db: Database,
    monkeypatch: pytest.MonkeyPatch,
    sample_resume: dict[str, Any],
) -> None:
    rendered = AsyncMock(return_value=render("single-column"))
    monkeypatch.setattr(shared_module, "render_resume_pdf", rendered)
    monkeypatch.setattr(ats_parse, "render_resume_pdf", rendered)
    async with connect() as mcp:
        master = await _master(mcp, sample_resume)
        await isolated_db.update_resume(
            master["resume_id"], {"processed_data": {"workExperience": "legacy text"}}
        )
        message = await call_error(mcp, tool, {"resume_id": master["resume_id"]})
    assert "stored data is invalid" in message
    assert "ValidationError" not in message
    rendered.assert_not_awaited()


async def test_score_resume_maps_invalid_stored_data_to_a_stable_error(
    isolated_db: Database, sample_resume: dict[str, Any]
) -> None:
    async with connect() as mcp:
        master = await _master(mcp, sample_resume)
        await isolated_db.update_resume(
            master["resume_id"], {"processed_data": {"workExperience": "legacy text"}}
        )
        message = await call_error(
            mcp,
            "score_resume",
            {
                "resume_id": master["resume_id"],
                "keywords": {"required_skills": ["python"]},
            },
        )
    assert "stored data is invalid" in message
    assert "ValidationError" not in message


async def test_create_master_requires_name_and_respects_limit(
    sample_resume: dict[str, Any],
) -> None:
    async with connect() as mcp:
        nameless = copy.deepcopy(sample_resume)
        nameless["personalInfo"]["name"] = " "
        assert "name is required" in await call_error(
            mcp, "create_master_resume", {"resume_data": nameless}
        )
        for _ in range(MAX_MASTER_RESUMES):
            await call(mcp, "create_master_resume", {"resume_data": sample_resume})
        message = await call_error(
            mcp, "create_master_resume", {"resume_data": sample_resume}
        )
        assert f"limit reached ({MAX_MASTER_RESUMES})" in message


async def test_add_job_caches_keywords_under_the_pipeline_hash(
    isolated_db: Database,
    sample_job_description: str,
    sample_job_keywords: dict[str, Any],
) -> None:
    async with connect() as mcp:
        job_id = await _job(mcp, sample_job_description, sample_job_keywords)
        stored = await isolated_db.get_job(job_id)
        assert stored["job_keywords_hash"] == _hash_job_content(stored["content"])
        assert (
            stored["job_keywords"]["required_skills"]
            == sample_job_keywords["required_skills"]
        )
        assert stored["company"] == "TechCorp"


async def test_add_job_arguments_reach_the_keywords_title_match_is_scored_on(
    isolated_db: Database,
    sample_resume: dict[str, Any],
    sample_job_description: str,
    sample_job_keywords: dict[str, Any],
) -> None:
    """A role passed as an argument, not inside keywords, must still be scored."""
    resume = copy.deepcopy(sample_resume)
    resume["personalInfo"]["title"] = "Staff Platform Engineer"
    async with connect() as mcp:
        master = await _master(mcp, resume)
        job = await call(
            mcp,
            "add_job",
            {
                "job_description": sample_job_description,
                "company": "TechCorp",
                "role": "Staff Platform Engineer",
                "location": "Berlin, Germany",
                "keywords": sample_job_keywords,
            },
        )
        assert job["location"] == "Berlin, Germany"
        stored = await isolated_db.get_job(job["job_id"])
        assert stored["job_keywords"]["role"] == "Staff Platform Engineer"
        assert stored["job_keywords"]["company"] == "TechCorp"
        assert stored["job_keywords"]["location"] == "Berlin, Germany"
        scored = await call(
            mcp,
            "score_resume",
            {"resume_id": master["resume_id"], "job_id": job["job_id"]},
        )
        assert scored["sub_scores"]["title_match"] == 100.0


async def test_set_job_keywords_keeps_the_stored_role_and_location(
    isolated_db: Database,
    sample_job_description: str,
    sample_job_keywords: dict[str, Any],
) -> None:
    async with connect() as mcp:
        job = await call(
            mcp,
            "add_job",
            {
                "job_description": sample_job_description,
                "role": "Staff Platform Engineer",
                "location": "Berlin, Germany",
            },
        )
        await call(
            mcp,
            "set_job_keywords",
            {"job_id": job["job_id"], "keywords": sample_job_keywords},
        )
        stored = await isolated_db.get_job(job["job_id"])
        assert stored["role"] == "Staff Platform Engineer"
        assert stored["job_keywords"]["role"] == "Staff Platform Engineer"
        assert stored["job_keywords"]["location"] == "Berlin, Germany"

        await call(
            mcp,
            "set_job_keywords",
            {
                "job_id": job["job_id"],
                "keywords": {**sample_job_keywords, "role": "Head of Platform"},
            },
        )
        stored = await isolated_db.get_job(job["job_id"])
        assert stored["role"] == "Head of Platform"
        assert stored["job_keywords"]["role"] == "Head of Platform"


@pytest.mark.parametrize(
    "empty",
    [{}, {"company": "TechCorp", "role": "Engineer"}, {"required_skills": [" "]}],
)
async def test_empty_keyword_payloads_are_rejected_before_caching(
    empty: dict[str, Any],
    isolated_db: Database,
    sample_job_description: str,
    sample_job_keywords: dict[str, Any],
) -> None:
    async with connect() as mcp:
        job_id = await _job(mcp, sample_job_description, sample_job_keywords)
        before = (await isolated_db.get_job(job_id))["job_keywords"]
        message = await call_error(
            mcp, "set_job_keywords", {"job_id": job_id, "keywords": empty}
        )
        added = await call_error(
            mcp,
            "add_job",
            {"job_description": sample_job_description, "keywords": empty},
        )
    assert "at least one of required_skills" in message
    assert "at least one of required_skills" in added
    assert (await isolated_db.get_job(job_id))["job_keywords"] == before
    async with isolated_db._session() as session:
        assert len((await session.execute(select(Job))).scalars().all()) == 1


async def test_add_job_with_keywords_is_one_transaction(
    isolated_db: Database,
    monkeypatch: pytest.MonkeyPatch,
    sample_job_description: str,
    sample_job_keywords: dict[str, Any],
) -> None:
    # Contention on a separate metadata write must not strand a job: the tool's
    # "retry the same call" advice would otherwise store a duplicate.
    monkeypatch.setattr(
        isolated_db, "update_job", AsyncMock(side_effect=DatabaseBusyError())
    )
    async with connect() as mcp:
        job_id = await _job(mcp, sample_job_description, sample_job_keywords)
    async with isolated_db._session() as session:
        stored = (await session.execute(select(Job))).scalars().all()
    assert [job.job_id for job in stored] == [job_id]
    assert stored[0].metadata_json["company"] == "TechCorp"
    assert stored[0].metadata_json["job_keywords"]["required_skills"]


async def test_save_tailored_rejects_dropped_entries_and_identity_changes(
    isolated_db: Database,
    sample_resume: dict[str, Any],
    sample_job_description: str,
    sample_job_keywords: dict[str, Any],
) -> None:
    async with connect() as mcp:
        master = await _master(mcp, sample_resume)
        job_id = await _job(mcp, sample_job_description, sample_job_keywords)

        dropped = copy.deepcopy(master["resume_data"])
        dropped["workExperience"].pop()
        renamed = copy.deepcopy(master["resume_data"])
        renamed["personalInfo"]["email"] = "someone@else.com"

        for candidate, expected in (
            (dropped, "workExperience"),
            (renamed, "personalInfo"),
        ):
            args = {"source_resume_id": master["resume_id"], "resume_data": candidate}
            report = await call(mcp, "validate_tailored_resume", args)
            assert not report["valid"]
            assert any(expected in v for v in report["violations"])
            message = await call_error(
                mcp, "save_tailored_resume", {**args, "job_id": job_id}
            )
            assert "rejected" in message
        assert len(await isolated_db.list_resumes()) == 1


async def test_validate_flags_invented_metrics(sample_resume: dict[str, Any]) -> None:
    async with connect() as mcp:
        master = await _master(mcp, sample_resume)
        padded = copy.deepcopy(master["resume_data"])
        padded["workExperience"][0]["description"][1] += ", cutting latency by 73%"
        report = await call(
            mcp,
            "validate_tailored_resume",
            {"source_resume_id": master["resume_id"], "resume_data": padded},
        )
        assert not report["valid"]
        assert "workExperience[0].description[1]" in report["violations"][0]
        assert "73%" not in json.dumps(report["repaired_resume_data"])


async def test_save_tailored_links_job_and_creates_tracker_card(
    sample_resume: dict[str, Any],
    sample_job_description: str,
    sample_job_keywords: dict[str, Any],
) -> None:
    async with connect() as mcp:
        master = await _master(mcp, sample_resume)
        job_id = await _job(mcp, sample_job_description, sample_job_keywords)
        tailored = copy.deepcopy(master["resume_data"])
        tailored["summary"] = (
            "Backend engineer with 6 years of experience building scalable Python "
            "FastAPI microservices."
        )
        tailored["workExperience"][0]["description"].reverse()

        saved = await call(
            mcp,
            "save_tailored_resume",
            {
                "source_resume_id": master["resume_id"],
                "job_id": job_id,
                "resume_data": tailored,
                "title": "TechCorp Backend",
            },
        )
        assert saved["parent_id"] == master["resume_id"] and not saved["is_master"]
        linked = await call(mcp, "get_resume_job", {"resume_id": saved["resume_id"]})
        assert (
            linked["job_id"] == job_id
            and linked["source_resume_id"] == master["resume_id"]
        )

        cards = (await call(mcp, "list_applications"))["applications"]
        assert [c["application_id"] for c in cards] == [saved["application_id"]]
        assert (
            cards[0]["company"] == "TechCorp" and cards[0]["role"] == "TechCorp Backend"
        )

        moved = await call(
            mcp,
            "update_application",
            {"application_id": saved["application_id"], "status": "interview"},
        )
        assert moved["status"] == "interview"


async def test_save_tailored_stores_the_ats_score(
    isolated_db: Database,
    sample_resume: dict[str, Any],
    sample_job_description: str,
    sample_job_keywords: dict[str, Any],
) -> None:
    async with connect() as mcp:
        master = await _master(mcp, sample_resume)
        job_id = await _job(mcp, sample_job_description, sample_job_keywords)
        saved = await call(
            mcp,
            "save_tailored_resume",
            {
                "source_resume_id": master["resume_id"],
                "job_id": job_id,
                "resume_data": master["resume_data"],
            },
        )
    improvement = await isolated_db.get_improvement_by_tailored_resume(
        saved["resume_id"]
    )
    assert improvement["ats_score"] == saved["ats_score"]
    assert saved["ats_score"]["score"]["overall_score"] > 0


async def test_recalculate_ats_score_refreshes_the_stored_score(
    isolated_db: Database,
    sample_resume: dict[str, Any],
    sample_job_description: str,
    sample_job_keywords: dict[str, Any],
) -> None:
    async with connect() as mcp:
        master = await _master(mcp, sample_resume)
        job_id = await _job(mcp, sample_job_description, sample_job_keywords)
        saved = await call(
            mcp,
            "save_tailored_resume",
            {
                "source_resume_id": master["resume_id"],
                "job_id": job_id,
                "resume_data": master["resume_data"],
            },
        )
        await isolated_db.set_ats_score(saved["resume_id"], {"stale": True})
        again = await call(
            mcp, "recalculate_ats_score", {"resume_id": saved["resume_id"]}
        )
        improvement = await isolated_db.get_improvement_by_tailored_resume(
            saved["resume_id"]
        )
        assert improvement["ats_score"] == again["ats_score"]
        assert again["ats_score"]["score"] == saved["ats_score"]["score"]

        message = await call_error(
            mcp, "recalculate_ats_score", {"resume_id": master["resume_id"]}
        )
    assert "only available for tailored resumes" in message


async def test_update_application_keeps_omitted_and_applies_explicit_null(
    sample_resume: dict[str, Any],
    sample_job_description: str,
    sample_job_keywords: dict[str, Any],
) -> None:
    async with connect() as mcp:
        master = await _master(mcp, sample_resume)
        job_id = await _job(mcp, sample_job_description, sample_job_keywords)
        card_ids = []
        for title in ("First", "Second"):
            saved = await call(
                mcp,
                "save_tailored_resume",
                {
                    "source_resume_id": master["resume_id"],
                    "job_id": job_id,
                    "resume_data": master["resume_data"],
                    "title": title,
                },
            )
            card_ids.append(saved["application_id"])
        card = card_ids[0]

        async def update(**fields: Any) -> dict[str, Any]:
            return await call(
                mcp, "update_application", {"application_id": card, **fields}
            )

        noted = await update(notes="call Friday", company="Acme")
        assert noted["notes"] == "call Friday" and noted["role"] == "First"
        kept = await update(role="Lead")
        assert kept["notes"] == "call Friday" and kept["company"] == "Acme"
        cleared = await update(notes=None, role=None)
        assert cleared["notes"] is None and cleared["role"] is None
        assert cleared["company"] == "Acme"
        await update(position=0)
        assert (await update(position=None))["position"] == 1
        assert "status" in await call_error(
            mcp, "update_application", {"application_id": card, "status": None}
        )
        assert "Nothing to update" in await call_error(
            mcp, "update_application", {"application_id": card}
        )


async def test_update_application_schema_hides_the_unset_default() -> None:
    async with connect() as mcp:
        listed = (await mcp.list_tools()).tools
    schema = next(t for t in listed if t.name == "update_application").input_schema
    assert schema["required"] == ["application_id"]
    for name in ("status", "position", "notes", "company", "role"):
        assert "default" not in schema["properties"][name]
    types = [option.get("type") for option in schema["properties"]["notes"]["anyOf"]]
    assert types == ["string", "null"]


async def test_score_resume_reports_missing_keywords(
    sample_resume: dict[str, Any],
    sample_job_description: str,
    sample_job_keywords: dict[str, Any],
) -> None:
    async with connect() as mcp:
        master = await _master(mcp, sample_resume)
        job_id = await _job(mcp, sample_job_description, sample_job_keywords)
        score = await call(
            mcp, "score_resume", {"resume_id": master["resume_id"], "job_id": job_id}
        )
        assert 0 < score["keyword_match_percentage"] < 100
        assert "Kubernetes" in score["missing_keywords"]
        assert 0 < score["overall_score"] <= 100


async def test_export_pdf_writes_file_with_the_route_print_url(
    sample_resume: dict[str, Any],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async with connect() as mcp:
        master = await _master(mcp, sample_resume)
        mcp_render = AsyncMock(return_value=_pdf(2))
        route_render = AsyncMock(return_value=_pdf(2))
        monkeypatch.setattr(export_module, "render_resume_pdf", mcp_render)
        monkeypatch.setattr(resumes_router, "render_resume_pdf", route_render)
        options = {
            "template": "modern",
            "pageSize": "LETTER",
            "marginTop": 15,
            "compactMode": True,
            "accentColor": "green",
            "lang": "en",
        }

        out = tmp_path / "cv.pdf"
        result = await call(
            mcp,
            "export_resume_pdf",
            {
                "resume_id": master["resume_id"],
                "output_path": str(out),
                "print_settings": options,
            },
        )
        assert result["page_count"] == 2 and out.read_bytes() == _pdf(2)

        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://t"
        ) as c:
            res = await c.get(
                f"/api/v1/resumes/{master['resume_id']}/pdf", params=options
            )
        assert res.status_code == 200
        mcp_url = urlsplit(mcp_render.await_args.args[0])
        route_url = urlsplit(route_render.await_args.args[0])
        assert mcp_url.path == route_url.path
        assert parse_qs(mcp_url.query) == parse_qs(route_url.query)
        assert (
            mcp_render.await_args.kwargs["margins"]
            == route_render.await_args.kwargs["margins"]
        )


async def test_export_pdf_render_failure_points_at_frontend(
    sample_resume: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    async with connect() as mcp:
        master = await _master(mcp, sample_resume)
        monkeypatch.setattr(
            export_module,
            "render_resume_pdf",
            AsyncMock(side_effect=PDFRenderError("boom")),
        )
        message = await call_error(
            mcp, "export_resume_pdf", {"resume_id": master["resume_id"]}
        )
        assert "frontend is running" in message and "boom" not in message


async def test_extract_document_text_reads_docx(tmp_path: Path) -> None:
    async with connect() as mcp:
        document = Document()
        document.add_paragraph("Jane Doe - Backend Engineer")
        path = tmp_path / "resume.docx"
        document.save(path)
        result = await call(mcp, "extract_document_text", {"file_path": str(path)})
        assert "Jane Doe - Backend Engineer" in result["markdown"]
        assert "Unsupported" in await call_error(
            mcp, "extract_document_text", {"file_path": str(tmp_path / "x.exe")}
        )


async def test_file_tools_read_off_the_event_loop(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    document = Document()
    document.add_paragraph("Jane Doe - Backend Engineer")
    document.save(tmp_path / "resume.docx")
    (tmp_path / "notes.md").write_text("# Notes", encoding="utf-8")
    (tmp_path / "cv.pdf").write_bytes(render("single-column"))
    watched = {"resume.docx", "notes.md", "cv.pdf"}
    reads: dict[str, int] = {}
    path_open = Path.open

    def spy_open(self: Path, *args: Any, **kwargs: Any) -> Any:
        if self.name in watched:
            reads[self.name] = threading.get_ident()
        return path_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", spy_open)
    async with connect() as mcp:
        for tool, name in (
            ("extract_document_text", "resume.docx"),
            ("extract_document_text", "notes.md"),
            ("parse_check_file", "cv.pdf"),
        ):
            await call(mcp, tool, {"file_path": str(tmp_path / name)})
    assert set(reads) == watched
    assert threading.get_ident() not in reads.values()


class _ReadSizes:
    """Wraps an opened file and records the size argument of every read()."""

    def __init__(self, handle: Any, sizes: list[int | None]) -> None:
        self._handle, self._sizes = handle, sizes

    def __enter__(self) -> "_ReadSizes":
        return self

    def __exit__(self, *exc: object) -> None:
        self._handle.close()

    def read(self, size: int | None = -1) -> bytes:
        self._sizes.append(size)
        return self._handle.read(size)


@pytest.mark.parametrize(
    ("tool", "name"),
    [
        ("extract_document_text", "notes.txt"),
        ("extract_document_text", "resume.docx"),
        ("parse_check_file", "cv.pdf"),
    ],
)
async def test_file_tools_read_at_most_the_cap_from_one_handle(
    tool: str, name: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Over the cap by one byte: nothing may be read beyond cap + 1, and the
    # tool must refuse it without a separate size check that a later write defeats.
    cap = shared_module.MAX_DOCUMENT_BYTES
    (tmp_path / name).write_bytes(b"x" * (cap + 1))
    sizes: list[int | None] = []
    path_open = Path.open

    def spy_open(self: Path, *args: Any, **kwargs: Any) -> Any:
        handle = path_open(self, *args, **kwargs)
        return _ReadSizes(handle, sizes) if self.name == name else handle

    monkeypatch.setattr(Path, "open", spy_open)
    async with connect() as mcp:
        message = await call_error(mcp, tool, {"file_path": str(tmp_path / name)})
    assert "File too large" in message
    assert sizes == [cap + 1]


def test_stdio_stdout_carries_only_protocol_messages(tmp_path: Path) -> None:
    initialize = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "test", "version": "0"},
        },
    }
    proc = subprocess.run(
        [sys.executable, "-m", "app.mcp_server"],
        input=json.dumps(initialize) + "\n",
        capture_output=True,
        text=True,
        timeout=60,
        env={**os.environ, "DATA_DIR": str(tmp_path / "data")},
        cwd=Path(__file__).resolve().parents[2],
    )
    lines = [line for line in proc.stdout.splitlines() if line.strip()]
    assert lines, proc.stderr
    for line in lines:
        assert json.loads(line)["jsonrpc"] == "2.0"
    assert json.loads(lines[0])["result"]["serverInfo"]["name"] == "resume-story"


async def test_parse_check_resume_renders_in_memory(
    monkeypatch: pytest.MonkeyPatch, isolated_db: Database
) -> None:
    async with connect() as mcp:
        created = await call(mcp, "create_master_resume", {"resume_data": john_doe()})
        rendered = AsyncMock(return_value=render("single-column"))
        monkeypatch.setattr(ats_parse, "render_resume_pdf", rendered)
        report = await call(
            mcp,
            "parse_check_resume",
            {
                "resume_id": created["resume_id"],
                "print_settings": {"template": "clean"},
            },
        )
    assert report["source"] == "render" and report["template"] == "clean"
    assert report["roundtrip"]["content_recall"] == 1.0
    assert "template=clean" in rendered.await_args.args[0]
    assert not (settings.data_dir / "exports").exists()


async def test_parse_check_resume_maps_extraction_failures_to_a_stable_error(
    monkeypatch: pytest.MonkeyPatch, isolated_db: Database
) -> None:
    async with connect() as mcp:
        created = await call(mcp, "create_master_resume", {"resume_data": john_doe()})
        monkeypatch.setattr(
            ats_parse,
            "parse_check_render",
            AsyncMock(side_effect=TimeoutError("/private/internal/detail")),
        )
        message = await call_error(
            mcp, "parse_check_resume", {"resume_id": created["resume_id"]}
        )
    assert "Could not parse-check this resume." in message
    assert "/private/internal/detail" not in message


async def test_parse_check_file(tmp_path: Path) -> None:
    path = tmp_path / "cv.pdf"
    path.write_bytes(render("two-column"))
    async with connect() as mcp:
        report = await call(mcp, "parse_check_file", {"file_path": str(path)})
        rejected = await call_error(
            mcp, "parse_check_file", {"file_path": str(tmp_path / "cv.doc")}
        )
    statuses = {c["id"]: c["status"] for c in report["checks"]}
    assert statuses["multi_column"] == "fail"
    assert "Unsupported" in rejected


async def _john_doe_job(mcp: Client) -> tuple[dict[str, Any], str]:
    master = await _master(mcp, john_doe())
    job_id = await _job(
        mcp,
        "Senior Python engineer: FastAPI, PostgreSQL, Kubernetes.",
        {"required_skills": ["Python", "FastAPI", "Kubernetes"]},
    )
    return master, job_id


async def test_tailor_and_verify_rejects_without_writing(
    isolated_db: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    rendered = AsyncMock(return_value=render("single-column"))
    monkeypatch.setattr(shared_module, "render_resume_pdf", rendered)
    async with connect() as mcp:
        master, job_id = await _john_doe_job(mcp)
        dropped = copy.deepcopy(master["resume_data"])
        dropped["workExperience"].pop()
        result = await call(
            mcp,
            "tailor_and_verify",
            {
                "source_resume_id": master["resume_id"],
                "job_id": job_id,
                "resume_data": dropped,
            },
        )
    assert result["saved"] is False and not result["validation"]["valid"]
    assert any("workExperience" in v for v in result["validation"]["violations"])
    assert len(await isolated_db.list_resumes()) == 1
    # The job's card is still the saved one holding the master: nothing was written.
    (card,) = await isolated_db.list_applications()
    assert (card["status"], card["resume_id"]) == ("saved", master["resume_id"])
    rendered.assert_not_awaited()


async def test_tailor_and_verify_keeps_the_save_when_verification_raises(
    isolated_db: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        shared_module,
        "render_resume_pdf",
        AsyncMock(return_value=render("single-column")),
    )
    monkeypatch.setattr(
        ats_parse, "parse_check_pdf", AsyncMock(side_effect=RuntimeError("secret"))
    )
    async with connect() as mcp:
        master, job_id = await _john_doe_job(mcp)
        result = await call(
            mcp,
            "tailor_and_verify",
            {
                "source_resume_id": master["resume_id"],
                "job_id": job_id,
                "resume_data": master["resume_data"],
            },
        )
    assert result["saved"] is True and result["validation"]["valid"]
    assert result["resume"]["application_id"]
    assert "verify_resume" in result["verify_error"]
    assert "secret" not in json.dumps(result)
    assert len(await isolated_db.list_resumes()) == 2
    assert len(await isolated_db.list_applications()) == 1


async def test_tailor_and_verify_saves_renders_once_and_reports_issues(
    isolated_db: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    rendered = AsyncMock(return_value=render("two-column"))
    monkeypatch.setattr(shared_module, "render_resume_pdf", rendered)
    async with connect() as mcp:
        master, job_id = await _john_doe_job(mcp)
        result = await call(
            mcp,
            "tailor_and_verify",
            {
                "source_resume_id": master["resume_id"],
                "job_id": job_id,
                "resume_data": master["resume_data"],
                "print_settings": {"template": "swiss-two-column"},
            },
        )
        linked = await call(
            mcp, "get_resume_job", {"resume_id": result["resume"]["resume_id"]}
        )
    assert result["saved"] is True and result["validation"]["valid"]
    assert linked["job_id"] == job_id
    assert result["resume"]["application_id"]
    assert len(await isolated_db.list_applications()) == 1
    assert result["score"]["keyword_match_percentage"] > 0
    assert result["page_count"] == 1
    assert result["parse_check"]["template"] == "swiss-two-column"
    assert {"multi_column", "low_order_fidelity"} <= set(result["issues"])
    assert "no_job_keywords" not in result["issues"]
    rendered.assert_awaited_once()
    assert "template=swiss-two-column" in rendered.await_args.args[0]


async def test_verify_resume_flags_page_limit_and_writes_nothing(
    isolated_db: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        shared_module, "render_resume_pdf", AsyncMock(return_value=_pdf(3))
    )
    async with connect() as mcp:
        master = await _master(mcp, john_doe())
        result = await call(
            mcp, "verify_resume", {"resume_id": master["resume_id"], "max_pages": 1}
        )
    assert result["page_count"] == 3 and "over_page_limit" in result["issues"]
    assert result["job_id"] is None and result["score"] is None
    assert len(await isolated_db.list_resumes()) == 1
    assert not (settings.data_dir / "exports").exists()


async def test_verify_resume_says_how_full_the_last_page_is(
    isolated_db: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        shared_module,
        "render_resume_pdf",
        AsyncMock(return_value=render("single-column")),
    )
    async with connect() as mcp:
        master = await _master(mcp, john_doe())
        result = await call(mcp, "verify_resume", {"resume_id": master["resume_id"]})
    # One page, and its text runs nearly to the foot.
    assert result["page_count"] == 1
    assert result["page_fills"] == [0.99]
    assert result["last_page_fill"] == 0.99


async def test_verify_resume_reports_weak_writing_with_paths(
    isolated_db: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        shared_module, "render_resume_pdf", AsyncMock(return_value=_pdf(1))
    )
    resume = john_doe()
    resume["workExperience"][0]["description"][0] = "Responsible for the build — CI"
    async with connect() as mcp:
        master = await _master(mcp, resume)
        result = await call(mcp, "verify_resume", {"resume_id": master["resume_id"]})
    assert "weak_writing" in result["issues"]
    hard = {
        (f["path"], f["rule"])
        for f in result["writing"]["findings"]
        if f["severity"] == "hard"
    }
    assert hard == {
        ("workExperience[0].description[0]", "weak_opener"),
        ("workExperience[0].description[0]", "em_dash"),
    }
    assert 0 <= result["writing"]["score"] < 100


async def test_verify_resume_in_cv_mode_reports_pages_without_a_limit(
    isolated_db: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        shared_module, "render_resume_pdf", AsyncMock(return_value=_pdf(3))
    )
    async with connect() as mcp:
        master = await _master(mcp, john_doe())
        result = await call(
            mcp,
            "verify_resume",
            {
                "resume_id": master["resume_id"],
                "max_pages": 1,
                "print_settings": {"cv_mode": True},
            },
        )
    assert result["page_count"] == 3 and result["max_pages"] is None
    assert "over_page_limit" not in result["issues"]


async def test_verify_resume_render_failure_still_scores(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        shared_module,
        "render_resume_pdf",
        AsyncMock(side_effect=PDFRenderError("chromium detail")),
    )
    async with connect() as mcp:
        master, job_id = await _john_doe_job(mcp)
        result = await call(
            mcp,
            "tailor_and_verify",
            {
                "source_resume_id": master["resume_id"],
                "job_id": job_id,
                "resume_data": master["resume_data"],
            },
        )
    assert result["saved"] is True and result["issues"][0] == "render_failed"
    assert "frontend is running" in result["render_error"]
    assert "chromium detail" not in json.dumps(result)
    assert result["score"] is not None and result["parse_check"] is None


async def test_verify_resume_flags_a_job_without_keywords(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        shared_module, "render_resume_pdf", AsyncMock(return_value=_pdf(1))
    )
    async with connect() as mcp:
        master = await _master(mcp, john_doe())
        job = await call(mcp, "add_job", {"job_description": "Python engineer"})
        result = await call(
            mcp,
            "verify_resume",
            {"resume_id": master["resume_id"], "job_id": job["job_id"]},
        )
    assert result["score"] is None
    assert "no_job_keywords" in result["issues"]


async def test_verify_resume_treats_stale_keywords_as_missing(
    isolated_db: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        shared_module, "render_resume_pdf", AsyncMock(return_value=_pdf(1))
    )
    async with connect() as mcp:
        master, job_id = await _john_doe_job(mcp)
        await isolated_db.update_job(job_id, {"content": "A different posting"})
        result = await call(
            mcp,
            "verify_resume",
            {"resume_id": master["resume_id"], "job_id": job_id},
        )
    assert result["score"] is None
    assert "no_job_keywords" in result["issues"]


async def test_verify_resume_treats_empty_keywords_as_missing(
    isolated_db: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        shared_module, "render_resume_pdf", AsyncMock(return_value=_pdf(1))
    )
    async with connect() as mcp:
        master, job_id = await _john_doe_job(mcp)
        empty = {"required_skills": [], "preferred_skills": [], "keywords": []}
        await isolated_db.update_job(job_id, {"job_keywords": empty})
        result = await call(
            mcp,
            "verify_resume",
            {"resume_id": master["resume_id"], "job_id": job_id},
        )
    assert result["score"] is None
    assert "no_job_keywords" in result["issues"]


async def test_verify_resume_uses_the_pdf_route_print_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mcp_render = AsyncMock(return_value=render("single-column"))
    route_render = AsyncMock(return_value=render("single-column"))
    monkeypatch.setattr(shared_module, "render_resume_pdf", mcp_render)
    monkeypatch.setattr(resumes_router, "render_resume_pdf", route_render)
    options = {
        "template": "modern",
        "pageSize": "LETTER",
        "marginTop": 15,
        "lang": "en",
    }
    async with connect() as mcp:
        master = await _master(mcp, john_doe())
        await call(
            mcp,
            "verify_resume",
            {"resume_id": master["resume_id"], "print_settings": options},
        )
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://t"
        ) as c:
            res = await c.get(
                f"/api/v1/resumes/{master['resume_id']}/pdf", params=options
            )
    assert res.status_code == 200
    mcp_url = urlsplit(mcp_render.await_args.args[0])
    route_url = urlsplit(route_render.await_args.args[0])
    assert mcp_url.path == route_url.path
    assert parse_qs(mcp_url.query) == parse_qs(route_url.query)
    assert mcp_render.await_args.kwargs == route_render.await_args.kwargs


async def test_shutdown_survives_a_failing_database_close(
    isolated_db: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    with monkeypatch.context() as patch:
        patch.setattr(
            isolated_db, "close", AsyncMock(side_effect=RuntimeError("dispose failed"))
        )
        async with connect():
            pass


async def test_get_resume_job_rejects_a_deleted_tailored_resume(
    isolated_db: Database,
    sample_resume: dict[str, Any],
    sample_job_description: str,
    sample_job_keywords: dict[str, Any],
) -> None:
    async with connect() as mcp:
        master = await _master(mcp, sample_resume)
        job_id = await _job(mcp, sample_job_description, sample_job_keywords)
        saved = await call(
            mcp,
            "save_tailored_resume",
            {
                "source_resume_id": master["resume_id"],
                "job_id": job_id,
                "resume_data": master["resume_data"],
            },
        )
        await isolated_db.delete_resume(saved["resume_id"])
        assert await isolated_db.get_improvement_by_tailored_resume(
            saved["resume_id"]
        ), "the improvement row outlives the resume"
        message = await call_error(
            mcp, "get_resume_job", {"resume_id": saved["resume_id"]}
        )
    assert "Resume not found" in message


async def test_verify_resume_flags_a_truncated_round_trip(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        shared_module,
        "render_resume_pdf",
        AsyncMock(return_value=render("single-column")),
    )
    async with connect() as mcp:
        master = await _master(mcp, john_doe())
        before = await call(mcp, "verify_resume", {"resume_id": master["resume_id"]})
        monkeypatch.setattr(roundtrip_module, "MAX_FIELDS", 3)
        after = await call(mcp, "verify_resume", {"resume_id": master["resume_id"]})
    assert not before["parse_check"]["roundtrip"]["truncated"]
    assert "roundtrip_truncated" not in before["issues"]
    assert after["parse_check"]["roundtrip"]["truncated"]
    assert "roundtrip_truncated" in after["issues"]


async def test_verify_resume_flags_a_failed_text_layer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        shared_module,
        "render_resume_pdf",
        AsyncMock(return_value=render("single-column")),
    )
    # Almost no extractable text, and no round trip to report missing fields.
    unreadable = ats_parse.build_report(
        ExtractedDocument(kind="pdf", text="Jane", page_count=1), source="render"
    )
    assert {c.id: c.status for c in unreadable.checks}["text_layer"] == "fail"
    monkeypatch.setattr(
        ats_parse, "parse_check_pdf", AsyncMock(return_value=unreadable)
    )
    async with connect() as mcp:
        master = await _master(mcp, john_doe())
        result = await call(mcp, "verify_resume", {"resume_id": master["resume_id"]})
        description = next(
            t for t in (await mcp.list_tools()).tools if t.name == "verify_resume"
        ).description
    assert "text_layer" in result["issues"]
    assert "text_layer" in description


async def test_resume_schema_rules_are_described_as_guidance() -> None:
    async with connect() as mcp:
        listed = (await mcp.list_tools()).tools
        description = next(
            t for t in listed if t.name == "get_resume_schema"
        ).description
        schema = await call(mcp, "get_resume_schema")
    assert "guidance" in description
    assert schema["rules"] == shared_module.AUTHORING_RULES


def test_diff_paths_reports_added_and_removed_nullable_keys() -> None:
    diff = shared_module.diff_paths
    assert diff({"a": 1}, {"a": 1, "b": None}) == ["b"]
    assert diff({"p": {"x": None}}, {"p": {}}) == ["p.x"]
    assert diff({"a": [{"k": None}]}, {"a": [{}]}) == ["a[0].k"]
    assert diff({"a": None, "b": [1]}, {"a": None, "b": [1]}) == []


async def test_tailored_saves_reject_oversized_resume_data_before_writing(
    isolated_db: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    rendered = AsyncMock(return_value=render("single-column"))
    monkeypatch.setattr(shared_module, "render_resume_pdf", rendered)
    limit = shared_module.MAX_SOURCE_CHARACTERS
    async with connect() as mcp:
        master, job_id = await _john_doe_job(mcp)
        oversized = copy.deepcopy(master["resume_data"])
        oversized["summary"] = "x" * (limit + 1)
        for name in ("save_tailored_resume", "tailor_and_verify"):
            message = await call_error(
                mcp,
                name,
                {
                    "source_resume_id": master["resume_id"],
                    "job_id": job_id,
                    "resume_data": oversized,
                },
            )
            assert f"exceeds {limit} characters" in message
    assert len(await isolated_db.list_resumes()) == 1
    # The job's card is still the saved one holding the master: nothing was written.
    (card,) = await isolated_db.list_applications()
    assert (card["status"], card["resume_id"]) == ("saved", master["resume_id"])
    rendered.assert_not_awaited()


async def test_validate_tailored_resume_applies_the_same_size_limit_as_the_save() -> (
    None
):
    limit = shared_module.MAX_SOURCE_CHARACTERS
    async with connect() as mcp:
        master = await _master(mcp, john_doe())
        oversized = copy.deepcopy(master["resume_data"])
        oversized["summary"] = "x" * (limit + 1)
        message = await call_error(
            mcp,
            "validate_tailored_resume",
            {"source_resume_id": master["resume_id"], "resume_data": oversized},
        )
    assert f"exceeds {limit} characters" in message


async def test_add_job_stores_one_spelling_of_the_country_and_returns_its_guide(
    isolated_db: Database,
    sample_job_description: str,
    sample_job_keywords: dict[str, Any],
) -> None:
    async with connect() as mcp:
        job = await call(
            mcp,
            "add_job",
            {
                "job_description": sample_job_description,
                "role": "Senior Backend Engineer",
                "country": "deutschland",
                "location": "Berlin",
                "keywords": sample_job_keywords,
            },
        )
        assert job["country"] == "Germany"
        assert job["country_guide"]["page_size"] == "A4"
        assert job["country_guide"]["currency"] == "EUR"
        stored = await isolated_db.get_job(job["job_id"])
        assert stored["country"] == "Germany"
        assert stored["job_keywords"]["country"] == "Germany"

        # New keywords without a country keep the stored one.
        kept = await call(
            mcp,
            "set_job_keywords",
            {"job_id": job["job_id"], "keywords": sample_job_keywords},
        )
        assert kept["country"] == "Germany"

        unlisted = await call(
            mcp,
            "add_job",
            {"job_description": sample_job_description, "country": "Portugal"},
        )
        assert unlisted["country"] == "Portugal"
        assert unlisted["country_guide"]["known"] is False

        # A job saved with only a location still knows its country.
        located = await call(
            mcp,
            "add_job",
            {"job_description": sample_job_description, "location": "Austin, USA"},
        )
        assert located["country"] == "United States"
        assert located["country_guide"]["page_size"] == "LETTER"

        without = await call(
            mcp, "add_job", {"job_description": sample_job_description}
        )
        assert without["country"] is None and without["country_guide"] is None


async def test_get_country_guide_answers_for_any_country() -> None:
    async with connect() as mcp:
        germany = await call(mcp, "get_country_guide", {"country": "DE"})
        assert germany["name"] == "Germany" and germany["known"] is True
        assert "Bruttojahresgehalt" in germany["salary"]
        unknown = await call(mcp, "get_country_guide", {"country": "Atlantis"})
        assert unknown["known"] is False and unknown["name"] == "Atlantis"
        listed = await call(mcp, "get_country_guide")
        assert {"code": "US", "name": "United States"} in listed["countries"]
        assert "empty" in await call_error(mcp, "get_country_guide", {"country": " "})


async def test_a_tailored_resume_takes_the_paper_size_and_page_cap_of_its_country(
    isolated_db: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    rendered = AsyncMock(return_value=render("single-column"))
    monkeypatch.setattr(shared_module, "render_resume_pdf", rendered)
    exported = AsyncMock(return_value=render("single-column"))
    monkeypatch.setattr(export_module, "render_resume_pdf", exported)
    async with connect() as mcp:
        master, job_id = await _john_doe_job(mcp)
        await isolated_db.update_job(job_id, {"country": "United States"})
        result = await call(
            mcp,
            "tailor_and_verify",
            {
                "source_resume_id": master["resume_id"],
                "job_id": job_id,
                "resume_data": master["resume_data"],
            },
        )
        resume_id = result["resume"]["resume_id"]
        # The verify render used US Letter, and the cap is the two pages a US resume gets.
        assert rendered.await_args.args[1] == "LETTER"
        assert result["max_pages"] == 2
        # The builder opens the resume on the same paper.
        stored = await isolated_db.get_resume(resume_id)
        assert stored["template_settings"]["pageSize"] == "LETTER"
        # The job's saved card took the resume and moved to Applied: one card, not two.
        cards = await isolated_db.list_applications()
        assert [card["status"] for card in cards] == ["applied"]
        assert cards[0]["resume_id"] == resume_id
        assert result["resume"]["application_status"] == "applied"

        exported_file = await call(
            mcp,
            "export_resume_pdf",
            {"resume_id": resume_id, "output_path": str(settings.data_dir / "us.pdf")},
        )
        assert exported_file["page_size"] == "LETTER"

        # An explicit setting still wins over the country.
        explicit = await call(
            mcp,
            "verify_resume",
            {
                "resume_id": resume_id,
                "print_settings": {"pageSize": "A4"},
                "max_pages": 1,
            },
        )
        assert rendered.await_args.args[1] == "A4"
        assert explicit["max_pages"] == 1


async def test_a_resume_cut_for_a_job_is_saved_and_held_to_two_pages(
    isolated_db: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A long master CV made a five-page resume, because nothing could be left out."""
    monkeypatch.setattr(
        shared_module, "render_resume_pdf", AsyncMock(return_value=_pdf(3))
    )
    async with connect() as mcp:
        master, job_id = await _john_doe_job(mcp)
        # A country whose recruiters accept three pages.
        await isolated_db.update_job(job_id, {"country": "United Arab Emirates"})
        guide = await call(mcp, "get_country_guide", {"country": "AE"})
        assert guide["max_pages"] == 3

        short = copy.deepcopy(master["resume_data"])
        stripe, figma = short["workExperience"]
        stripe["description"] = stripe["description"][:1]
        stripe["descriptionStyles"] = stripe["descriptionStyles"][:1]
        figma["description"], figma["descriptionStyles"] = [], []
        short["additional"]["technicalSkills"] = ["Go", "Python", "Kubernetes"]
        args = {
            "source_resume_id": master["resume_id"],
            "job_id": job_id,
            "resume_data": short,
            "applied": False,
        }

        # Leaving something out by accident is still refused.
        refused = await call(mcp, "tailor_and_verify", args)
        assert refused["saved"] is False
        assert len(await isolated_db.list_resumes()) == 1
        checked = await call(
            mcp,
            "validate_tailored_resume",
            {
                "source_resume_id": master["resume_id"],
                "resume_data": short,
                "cut": True,
            },
        )
        assert checked["valid"] and checked["cuts"]["bullets_shown"] == 1

        result = await call(mcp, "tailor_and_verify", {**args, "cut": True})
        assert result["saved"] is True
        assert result["validation"]["cuts"] == {
            "bullets_shown": 1,
            "bullets_in_hidden_sections": 0,
            "bullets_in_source": 3,
            "entries_left_out": [],
            "list_items_left_out": 2,
            "sections_hidden": [],
        }
        # Two pages is the cap, whatever longer resume the country accepts.
        assert result["max_pages"] == 2
        assert result["page_count"] == 3 and "over_page_limit" in result["issues"]
        # These pages are blank, so there is nothing to measure on the last one.
        assert result["last_page_fill"] is None
        assert result["page_fills"] == [None, None, None]
        later = await call(
            mcp, "verify_resume", {"resume_id": result["resume"]["resume_id"]}
        )
        assert later["max_pages"] == 2 and "over_page_limit" in later["issues"]

        saved = await call(
            mcp, "get_resume", {"resume_id": result["resume"]["resume_id"]}
        )
        kept = saved["resume_data"]["workExperience"]
        assert [len(role["description"]) for role in kept] == [1, 0]
        # Both roles are still there, and the master CV lost nothing.
        assert [role["company"] for role in kept] == ["Stripe", "Figma"]
        again = await call(mcp, "get_resume", {"resume_id": master["resume_id"]})
        assert [
            len(role["description"]) for role in again["resume_data"]["workExperience"]
        ] == [2, 1]
        assert len(again["resume_data"]["additional"]["technicalSkills"]) == 5


async def test_exports_follow_the_formatting_chosen_in_the_builder(
    isolated_db: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    exported = AsyncMock(return_value=render("single-column"))
    monkeypatch.setattr(export_module, "render_resume_pdf", exported)
    async with connect() as mcp:
        master = await _master(mcp, john_doe())
        await isolated_db.save_template_settings(
            master["resume_id"],
            {
                "template": "modern",
                "pageSize": "LETTER",
                "margins": {"top": 12, "bottom": 12, "left": 14, "right": 14},
                "spacing": {"section": 2, "item": 1, "lineHeight": 2},
                "fontSize": {"base": 2, "headerScale": 4, "headerFont": "sans-serif"},
                "session": "tab-1",
                "revision": 3,
            },
        )
        result = await call(
            mcp,
            "export_resume_pdf",
            {
                "resume_id": master["resume_id"],
                "output_path": str(settings.data_dir / "styled.pdf"),
            },
        )
    assert result["template"] == "modern" and result["page_size"] == "LETTER"
    url, page_size = exported.await_args.args[:2]
    assert page_size == "LETTER"
    assert "template=modern" in url and "fontSize=2" in url and "itemSpacing=1" in url
    assert exported.await_args.kwargs["margins"] == {
        "top": 12,
        "right": 14,
        "bottom": 12,
        "left": 14,
    }


async def test_answers_round_trip_between_the_agent_and_the_web_api(
    isolated_db: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        shared_module,
        "render_resume_pdf",
        AsyncMock(return_value=render("single-column")),
    )
    async with connect() as mcp:
        reusable = await call(mcp, "get_answers")
        keys = [answer["key"] for answer in reusable["answers"]]
        # What a recruiter asks in a call; facts about the user and per-job questions
        # are not in this list.
        assert "about_yourself" in keys and "reason_for_leaving" in keys
        assert "salary_expectation" not in keys and "notice_period" not in keys
        assert {answer["status"] for answer in reusable["answers"]} == {"needs_input"}

        saved = await call(
            mcp,
            "save_answers",
            {
                "answers": [
                    {
                        "key": "notice_period",
                        "question": "What is your notice period, or when can you start?",
                        "answer": "Three months",
                    }
                ]
            },
        )
        # A fact about the user goes to the master CV, not into this list.
        assert len(saved["answers"]) == len(keys)
        career = await call(mcp, "get_career_file")
        notice = next(q for q in career["questions"] if q["key"] == "notice_period")
        assert notice["answer"] == "Three months"

        master, job_id = await _john_doe_job(mcp)
        tailored = await call(
            mcp,
            "tailor_and_verify",
            {
                "source_resume_id": master["resume_id"],
                "job_id": job_id,
                "resume_data": master["resume_data"],
            },
        )
        resume_id = tailored["resume"]["resume_id"]
        written = await call(
            mcp,
            "save_answers",
            {
                "resume_id": resume_id,
                "answers": [
                    {
                        "question": "What is your expected salary?",
                        "answer": "EUR 60,000 to 70,000",
                        "status": "draft",
                    },
                    {"question": "Do you need visa sponsorship?"},
                ],
            },
        )
        assert [answer["status"] for answer in written["answers"]] == [
            "draft",
            "needs_input",
        ]
        assert (
            "not found"
            in (
                await call_error(
                    mcp, "save_answers", {"resume_id": "nope", "answers": []}
                )
            ).lower()
        )
        assert "empty" in await call_error(mcp, "save_answers", {"answers": []})

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as http:
        seen = (await http.get(f"/api/v1/answers?resume_id={resume_id}")).json()
        assert [item["question"] for item in seen["items"]] == [
            "What is your expected salary?",
            "Do you need visa sponsorship?",
        ]
        # The application shows the master CV's facts without asking for them again.
        notice = next(f for f in seen["about_you"] if f["key"] == "notice_period")
        assert notice["answer"] == "Three months"
        reusable_seen = (await http.get("/api/v1/answers")).json()["items"]
        assert "notice_period" not in {item["key"] for item in reusable_seen}


async def test_add_job_puts_the_job_on_the_tracker_with_its_link_and_translation(
    isolated_db: Database,
    sample_resume: dict[str, Any],
    sample_job_keywords: dict[str, Any],
) -> None:
    german = (
        "Wir suchen eine Person, die mit dem Team an der Plattform arbeitet und "
        "für die Kunden in der Stadt da ist, und wir bieten dir ein gutes Umfeld."
    )
    async with connect() as mcp:
        # Without a master resume there is nothing for a card to hold.
        orphan = await call(mcp, "add_job", {"job_description": german})
        assert "application_id" not in orphan
        master = await _master(mcp, sample_resume)
        job = await call(
            mcp,
            "add_job",
            {
                "job_description": german,
                "company": "Acme",
                "role": "Platform Engineer",
                "country": "DE",
                "keywords": sample_job_keywords,
                "source_url": "https://jobs.example.com/1",
                "translation": "We are looking for a person...",
            },
        )
        assert job["language"] == "de"
        assert job["translation"] == "We are looking for a person..."
        assert job["source_url"] == "https://jobs.example.com/1"
        card = await call(
            mcp, "get_application", {"application_id": job["application_id"]}
        )
        assert card["status"] == "saved"
        assert card["resume_id"] == master["resume_id"]
        assert card["has_resume"] is False
        assert card["job"]["country"] == "Germany"
        assert card["fit"]["available"] is True
        untracked = await call(
            mcp, "add_job", {"job_description": german, "track": False}
        )
        assert "application_id" not in untracked
        updated = await call(
            mcp,
            "set_job_translation",
            {
                "job_id": job["job_id"],
                "translation": "A better version.",
                "language": "DE",
            },
        )
        assert updated["translation"] == "A better version."
        assert updated["language"] == "de"
        assert "empty" in await call_error(
            mcp, "set_job_translation", {"job_id": job["job_id"], "translation": " "}
        )
    assert len(await isolated_db.list_applications()) == 1


async def test_job_fit_reports_strong_points_and_gaps_before_tailoring(
    isolated_db: Database,
    sample_resume: dict[str, Any],
    sample_job_description: str,
    sample_job_keywords: dict[str, Any],
) -> None:
    async with connect() as mcp:
        master = await _master(mcp, sample_resume)
        job_id = await _job(mcp, sample_job_description, sample_job_keywords)
        fit = await call(mcp, "get_job_fit", {"job_id": job_id})
        assert fit["resume_id"] == master["resume_id"]
        assert fit["available"] is True
        assert 0 <= fit["match_percentage"] <= 100
        assert fit["total"] == len(fit["strong"]) + len(fit["gaps"])
        assert fit["band"] in ("strong", "good", "stretch")
        bare = await call(
            mcp, "add_job", {"job_description": "A job with no keywords."}
        )
        assert "set_job_keywords" in await call_error(
            mcp, "get_job_fit", {"job_id": bare["job_id"]}
        )


async def test_the_agent_judges_the_fit_and_the_app_checks_its_proof(
    isolated_db: Database,
    sample_resume: dict[str, Any],
    sample_job_description: str,
    sample_job_keywords: dict[str, Any],
) -> None:
    async with connect() as mcp:
        master = await _master(mcp, sample_resume)
        job_id = await _job(mcp, sample_job_description, sample_job_keywords)
        assert (await call(mcp, "get_job_fit", {"job_id": job_id}))["judged"] is False

        line = master["resume_data"]["workExperience"][0]["description"][0]
        verdicts = [
            {
                "requirement": "Runs services at scale",
                "kind": "required",
                "verdict": "shown",
                "evidence": line,
                "note": "The same work, in the CV's words.",
            },
            {
                "requirement": "Private cloud on VMware",
                "kind": "required",
                "verdict": "missing",
            },
        ]
        saved = await call(
            mcp, "set_job_fit", {"job_id": job_id, "requirements": verdicts}
        )
        assert saved["judged"] is True
        assert saved["match_percentage"] == 50.0
        assert saved["resume_id"] == master["resume_id"]

        fit = await call(mcp, "get_job_fit", {"job_id": job_id})
        assert fit["judged"] is True and fit["total"] == 2
        assert fit["strong"][0]["keyword"] == "Runs services at scale"
        assert fit["strong"][0]["evidence"] == line
        assert [term["keyword"] for term in fit["gaps"]] == ["Private cloud on VMware"]
        card = (await isolated_db.list_applications())[0]
        application = await call(
            mcp, "get_application", {"application_id": card["application_id"]}
        )
        assert application["fit"]["judged"] is True
        assert application["fit"]["match_percentage"] == 50.0

        # A line the master CV does not hold proves nothing: nothing is saved.
        verdicts[1] = {
            "requirement": "Private cloud on VMware",
            "verdict": "shown",
            "evidence": "Ran vSphere, vSAN and NSX-T for 600 virtual machines",
        }
        error = await call_error(
            mcp, "set_job_fit", {"job_id": job_id, "requirements": verdicts}
        )
        assert "not in the master CV" in error and "Private cloud on VMware" in error
        kept = await call(mcp, "get_job_fit", {"job_id": job_id})
        assert kept["match_percentage"] == 50.0
        assert [term["keyword"] for term in kept["gaps"]] == ["Private cloud on VMware"]


async def test_a_pasted_reply_moves_the_card_and_lessons_reach_insights(
    isolated_db: Database,
    sample_resume: dict[str, Any],
    sample_job_description: str,
    sample_job_keywords: dict[str, Any],
) -> None:
    async with connect() as mcp:
        await _master(mcp, sample_resume)
        job = await call(
            mcp,
            "add_job",
            {
                "job_description": sample_job_description,
                "keywords": sample_job_keywords,
            },
        )
        card_id = job["application_id"]
        await call(
            mcp, "update_application", {"application_id": card_id, "status": "applied"}
        )
        invited = await call(
            mcp,
            "add_application_event",
            {
                "application_id": card_id,
                "body": "We would like to invite you to an interview next week.",
            },
        )
        assert invited["moved"] is True
        assert invited["application"]["status"] == "interview"
        note = await call(
            mcp,
            "add_application_event",
            {"application_id": card_id, "body": "Sam leads the panel.", "kind": "note"},
        )
        assert note["moved"] is False and note["event"]["kind"] == "note"
        rejected = await call(
            mcp,
            "add_application_event",
            {
                "application_id": card_id,
                "body": "We regret to inform you that we chose another candidate.",
            },
        )
        assert rejected["application"]["status"] == "rejected"
        # The card was in Interview, so that is where it ended.
        assert rejected["application"]["rejection_stage"] == "interview"
        await call(
            mcp,
            "update_application",
            {"application_id": card_id, "lessons": "Prepare the system design round."},
        )
        insights = await call(mcp, "get_insights")
        assert insights["rejections_by_stage"] == {"interview": 1}
        assert insights["replies"] == 1
        assert insights["lessons"][0]["lessons"] == "Prepare the system design round."
        timeline = (await call(mcp, "get_application", {"application_id": card_id}))[
            "events"
        ]
        assert [event["kind"] for event in timeline] == [
            "status",
            "reply",
            "status",
            "note",
            "reply",
            "status",
        ]
        assert "not found" in await call_error(
            mcp, "add_application_event", {"application_id": "nope", "body": "x"}
        )


async def test_the_career_file_collects_documents_and_questions(
    isolated_db: Database, tmp_path: Path
) -> None:
    letter = tmp_path / "cover-letter.md"
    letter.write_text("# Cover letter\nI ran security at Acme for four years.")
    async with connect() as mcp:
        added = await call(
            mcp,
            "add_career_document",
            {"kind": "cover_letter", "file_path": str(letter)},
        )
        assert added["title"] == "cover-letter"
        await call(
            mcp,
            "add_career_document",
            {"kind": "notes", "content": "Led the SOC 2 audit.", "title": "Security"},
        )
        assert "exactly one" in await call_error(
            mcp, "add_career_document", {"kind": "notes"}
        )
        asked = await call(
            mcp,
            "save_career_questions",
            {
                "questions": [
                    {
                        "topic": "Security",
                        "question": "What did you own in the warehouse move?",
                        "purpose": "Owned __ for the SOC 2 audit",
                    },
                    {
                        "topic": "Team",
                        "question": "How many engineers did you lead?",
                        "purpose": "Led a team of __ engineers",
                    },
                ]
            },
        )
        assert [q["status"] for q in asked["questions"]] == ["open", "open"]
        first = asked["questions"][0]
        # The same wording updates the question instead of adding a third.
        answered = await call(
            mcp,
            "save_career_questions",
            {
                "questions": [
                    {
                        "question": "what did you own in the warehouse move?",
                        "answer": "The floor plan and the stock count.",
                    }
                ]
            },
        )
        assert len(answered["questions"]) == 2
        assert answered["questions"][0]["status"] == "answered"
        merged = await call(
            mcp,
            "save_career_questions",
            {"questions": [{"question_id": first["question_id"], "status": "merged"}]},
        )
        assert merged["questions"][0]["status"] == "merged"
        assert merged["questions"][0]["answer"] == "The floor plan and the stock count."
        career = await call(mcp, "get_career_file")
        assert [doc["kind"] for doc in career["documents"]] == ["cover_letter", "notes"]
        assert "four years" in career["documents"][0]["content"]
        assert len(career["questions"]) == 2


async def test_interview_prep_is_stored_for_the_application_page(
    isolated_db: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        shared_module,
        "render_resume_pdf",
        AsyncMock(return_value=render("single-column")),
    )
    prep = {
        "role_fit_analysis": ["Ran platforms at this scale."],
        "resume_questions": [
            {
                "question": "Tell me about the migration.",
                "suggested_answer_points": ["Scope"],
            }
        ],
        "project_follow_ups": [],
        "skill_gaps": [
            {
                "skill": "Go",
                "why_it_matters": "Core language",
                "preparation_suggestion": "Tour",
            }
        ],
        "talking_points": ["The outage story."],
    }
    async with connect() as mcp:
        master, job_id = await _john_doe_job(mcp)
        result = await call(
            mcp,
            "tailor_and_verify",
            {
                "source_resume_id": master["resume_id"],
                "job_id": job_id,
                "resume_data": master["resume_data"],
            },
        )
        resume_id = result["resume"]["resume_id"]
        await call(
            mcp, "set_interview_prep", {"resume_id": resume_id, "interview_prep": prep}
        )
    stored = await isolated_db.get_resume(resume_id)
    assert json.loads(stored["interview_prep"])["talking_points"] == [
        "The outage story."
    ]


async def test_an_agent_takes_work_from_the_app_and_reports_on_it(
    isolated_db: Database,
) -> None:
    from app.services import agent_tasks

    async with connect() as mcp:
        # Nothing was handed over: it looks once and comes back empty.
        empty = await call(mcp, "wait_for_task", {"timeout_seconds": 0})
        assert empty == {"task": None, "instructions": None}

        queued = await agent_tasks.submit("review_master_cv", app_may_start=False)
        taken = await call(mcp, "wait_for_task", {"timeout_seconds": 0})
        task_id = taken["task"]["task_id"]
        assert task_id == queued["task_id"]
        assert taken["task"]["worker"] == "session"
        # The task says what to do, and how to report.
        assert "get_career_file" in taken["instructions"]
        assert f"complete_agent_task task_id={task_id}" in taken["instructions"]

        # A report needs something in it, and a task that exists.
        assert "summary" in await call_error(
            mcp, "complete_agent_task", {"task_id": task_id}
        )
        assert "not running" in await call_error(
            mcp, "complete_agent_task", {"task_id": "nope", "summary": "Done."}
        )

        done = await call(
            mcp,
            "complete_agent_task",
            {"task_id": task_id, "summary": "Read 3 roles. Asked 9 questions."},
        )
        assert done["task"]["status"] == "done"
        # It cannot be reported twice.
        assert "not running" in await call_error(
            mcp, "complete_agent_task", {"task_id": task_id, "summary": "Again."}
        )
    stored = await isolated_db.get_agent_task(task_id)
    assert stored["summary"] == "Read 3 roles. Asked 9 questions."


async def test_an_agent_cannot_pile_questions_on_the_user(
    isolated_db: Database,
) -> None:
    asks = [
        {"topic": "Scope", "question": f"Question {n}?", "purpose": f"Line {n}: __"}
        for n in range(8)
    ]
    async with connect() as mcp:
        first = await call(mcp, "save_career_questions", {"questions": asks})
        # Five wait for the user; the rest are not saved, and the agent is told to stop.
        assert [q["question"] for q in first["questions"]] == [
            f"Question {n}?" for n in range(5)
        ]
        assert first["not_saved"] == ["Question 5?", "Question 6?", "Question 7?"]
        assert "Do not ask more" in first["note"]

        # Asking again changes nothing while five are waiting.
        again = await call(
            mcp,
            "save_career_questions",
            {"questions": [{"question": "One more?", "purpose": "One more: __"}]},
        )
        assert again["not_saved"] == ["One more?"]
        assert len(again["questions"]) == 5

        # What is not an ask is never held back: an answer the user gave in chat,
        # a requirement of a job, a fact every recruiter asks for, a status change.
        waiting = first["questions"][0]["question_id"]
        kept = await call(
            mcp,
            "save_career_questions",
            {
                "questions": [
                    {"question": "Team size at Acme?", "answer": "Twelve."},
                    {"question": "Kubernetes?", "source": "gap", "job_id": "j1"},
                    {
                        "key": "notice_period",
                        "question": "Notice?",
                        "answer": "1 month",
                    },
                    {"question_id": waiting, "status": "skipped"},
                ]
            },
        )
        assert "not_saved" not in kept
        assert len(kept["questions"]) == 8

        # One was skipped, so one more can be asked, and only one.
        more = await call(
            mcp,
            "save_career_questions",
            {
                "questions": [
                    {"question": "Budget?", "purpose": "Owned a budget of __"},
                    {"question": "Headcount?", "purpose": "Led __ people"},
                ]
            },
        )
        assert more["not_saved"] == ["Headcount?"]

    stored = await isolated_db.list_profile_questions()
    waiting_now = [
        q
        for q in stored
        if q["source"] == "agent" and q["status"] == "open" and not q["job_id"]
    ]
    assert len(waiting_now) == 5


async def test_a_run_that_may_not_ask_can_still_record_and_mark(
    isolated_db: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.mcp_server.tools.save_career_questions import NEW_QUESTIONS_VARIABLE

    async with connect() as mcp:
        asked = await call(
            mcp,
            "save_career_questions",
            {"questions": [{"question": "Team size?", "purpose": "Led a team of __"}]},
        )
        question_id = asked["questions"][0]["question_id"]

        monkeypatch.setenv(NEW_QUESTIONS_VARIABLE, "off")
        result = await call(
            mcp,
            "save_career_questions",
            {
                "questions": [
                    {"question_id": question_id, "status": "merged"},
                    {
                        "topic": "Offices",
                        "question": "Which two cities?",
                        "purpose": "Opened offices in __",
                    },
                ]
            },
        )

    assert result["not_saved"] == ["Which two cities?"]
    assert "asks nothing new" in result["note"]
    stored = await isolated_db.list_profile_questions()
    assert [(q["question"], q["status"]) for q in stored] == [("Team size?", "merged")]


async def test_a_question_must_say_which_resume_line_it_is_for(
    isolated_db: Database,
) -> None:
    """A resume tool asks for what goes on a resume, and shows the user why."""
    async with connect() as mcp:
        result = await call(
            mcp,
            "save_career_questions",
            {
                "questions": [
                    {
                        "topic": "Head of Platform",
                        "question": "How many people reported to you?",
                        "purpose": "Led a team of __ engineers across two sites",
                    },
                    # An interview question: there is no resume line to give it.
                    {
                        "topic": "Migration",
                        "question": "Describe one case where the new cluster "
                        "made a release slower to ship.",
                    },
                    {
                        "topic": "Budget",
                        "question": "Which costs stayed with you?",
                        "purpose": "  ",
                    },
                ]
            },
        )

        assert [q["question"] for q in result["questions"]] == [
            "How many people reported to you?"
        ]
        assert result["questions"][0]["purpose"] == (
            "Led a team of __ engineers across two sites"
        )
        assert result["not_saved"] == [
            "Describe one case where the new cluster made a release slower to ship.",
            "Which costs stayed with you?",
        ]
        assert "without a purpose" in result["note"]

        # What the user tells the agent in chat is theirs to add, whatever it is about.
        told = await call(
            mcp,
            "save_career_questions",
            {
                "questions": [
                    {
                        "question": "The migration, in your words?",
                        "answer": "Moved 40 services to the new cluster in nine months.",
                    }
                ]
            },
        )
        assert "not_saved" not in told

    career = await isolated_db.list_profile_questions()
    assert [q["purpose"] for q in career] == [
        "Led a team of __ engineers across two sites",
        "",
    ]


async def test_a_resume_written_before_the_user_sends_it_leaves_the_card_in_saved(
    isolated_db: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The agent writes an application as soon as a posting is saved; nothing was sent."""
    monkeypatch.setattr(
        shared_module,
        "render_resume_pdf",
        AsyncMock(return_value=render("single-column")),
    )
    async with connect() as mcp:
        master, job_id = await _john_doe_job(mcp)
        written = await call(
            mcp,
            "tailor_and_verify",
            {
                "source_resume_id": master["resume_id"],
                "job_id": job_id,
                "resume_data": master["resume_data"],
                "applied": False,
            },
        )
    assert written["saved"] is True
    (card,) = await isolated_db.list_applications()
    # The card took the new resume, and still says the user has not applied.
    assert card["resume_id"] == written["resume"]["resume_id"]
    assert (card["status"], card["applied_at"]) == ("saved", None)
    assert written["resume"]["application_status"] == "saved"


async def test_a_resume_the_user_asked_for_in_chat_still_moves_the_card_to_applied(
    isolated_db: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        shared_module,
        "render_resume_pdf",
        AsyncMock(return_value=render("single-column")),
    )
    async with connect() as mcp:
        master, job_id = await _john_doe_job(mcp)
        await call(
            mcp,
            "tailor_and_verify",
            {
                "source_resume_id": master["resume_id"],
                "job_id": job_id,
                "resume_data": master["resume_data"],
            },
        )
    (card,) = await isolated_db.list_applications()
    assert card["status"] == "applied"


async def test_interview_prep_keeps_what_was_read_about_the_employer_and_the_answers(
    isolated_db: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        shared_module,
        "render_resume_pdf",
        AsyncMock(return_value=render("single-column")),
    )
    prep = {
        "role_fit_analysis": ["Ran platforms at this scale."],
        "company_research": [
            {
                "note": "Moved its booking engine to the cloud in 2025.",
                "source": "https://example.com/news/cloud",
            }
        ],
        "resume_questions": [
            {
                "question": "Tell me about the migration.",
                "answer": "I led the move of 40 services in nine months.",
                "suggested_answer_points": ["40 services", "nine months"],
            }
        ],
        "project_follow_ups": [],
        "skill_gaps": [],
        "talking_points": [],
        "questions_to_ask": ["How is the platform team split from the product teams?"],
    }
    async with connect() as mcp:
        master, job_id = await _john_doe_job(mcp)
        result = await call(
            mcp,
            "tailor_and_verify",
            {
                "source_resume_id": master["resume_id"],
                "job_id": job_id,
                "resume_data": master["resume_data"],
                "applied": False,
            },
        )
        await call(
            mcp,
            "set_interview_prep",
            {"resume_id": result["resume"]["resume_id"], "interview_prep": prep},
        )
    (card,) = await isolated_db.list_applications()
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as http:
        page = (await http.get(f"/api/v1/applications/{card['application_id']}")).json()
    shown = page["interview_prep"]
    assert shown["company_research"] == prep["company_research"]
    assert (
        shown["resume_questions"][0]["answer"] == prep["resume_questions"][0]["answer"]
    )
    assert shown["questions_to_ask"] == prep["questions_to_ask"]
    # Preparation saved before these existed still reads.
    old = {
        key: prep[key] for key in ("role_fit_analysis", "skill_gaps", "talking_points")
    }
    old |= {"resume_questions": [{"question": "Why us?"}], "project_follow_ups": []}
    await isolated_db.update_resume(
        result["resume"]["resume_id"], {"interview_prep": json.dumps(old)}
    )
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as http:
        page = (await http.get(f"/api/v1/applications/{card['application_id']}")).json()
    assert page["interview_prep"]["company_research"] == []
    assert page["interview_prep"]["resume_questions"][0]["answer"] is None


async def test_whoever_does_a_long_task_reads_its_steps_from_the_app(
    isolated_db: Database,
) -> None:
    from app.services import agent_tasks

    async with connect() as mcp:
        assert "not found" in await call_error(
            mcp, "get_agent_task", {"task_id": "nope"}
        )
        queued = await agent_tasks.submit(
            "prepare_application", subject_id="app-1", app_may_start=False
        )
        taken = await call(mcp, "wait_for_task", {"timeout_seconds": 0})
        task_id = taken["task"]["task_id"]
        assert task_id == queued["task_id"]
        # The session gets a hand-over, not the steps.
        assert f"get_agent_task task_id={task_id}" in taken["instructions"]
        assert "tailor_and_verify" not in taken["instructions"]

        steps = await call(mcp, "get_agent_task", {"task_id": task_id})
        assert steps["task"]["subject_id"] == "app-1"
        assert "get_application application_id=app-1" in steps["instructions"]
        assert f"complete_agent_task task_id={task_id}" in steps["instructions"]

        await call(
            mcp, "complete_agent_task", {"task_id": task_id, "summary": "Fit 71%."}
        )
        # Reported: there is nothing left to do.
        after = await call(mcp, "get_agent_task", {"task_id": task_id})
        assert after["task"]["status"] == "done" and after["instructions"] is None
