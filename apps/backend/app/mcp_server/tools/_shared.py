"""Helpers and constants shared by the MCP tools."""

import copy
import functools
import json
import logging
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, ParamSpec, TypeVar, get_args
from uuid import uuid4

import anyio.to_thread
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.ai_limits import MAX_SOURCE_CHARACTERS
from app.config import settings
from app.database import DatabaseBusyError, ResumeNotFoundError, db
from app.pdf import render_resume_pdf
from app.routers.resumes import (
    _cached_job_keywords,
    _get_original_resume_data,
    _grounding_master_data,
    _hash_job_content,
    _score_tailored_data,
    _validate_confirm_payload,
)
from app.schemas import ResumeData, normalize_resume_data
from app.schemas.models import PageFitSettings, TemplateSettings
from app.services.ats import compute_ats_score
from app.services.country_guide import country_guide, find_country
from app.services.improver import generate_improvements
from app.services.page_fit import print_margins, resume_print_url
from app.services.refiner import analyze_keyword_gaps, calculate_keyword_match
from app.services.resume_cut import cut_source
from app.services.resume_layout import (
    OFFERED_LAYOUTS,
    job_country,
    max_pages_for,
    recommended_layout,
)
from app.services.resume_preservation import (
    finalize_ai_resume,
    grounding_review_warnings,
)

logger = logging.getLogger(__name__)

P = ParamSpec("P")
R = TypeVar("R")

TEMPLATES: list[str] = list(
    get_args(PageFitSettings.model_fields["template"].annotation)
)
MAX_TITLE_LENGTH = 80
MAX_DOCUMENT_BYTES = 4 * 1024 * 1024
MAX_DIFF_PATHS = 25

AUTHORING_RULES = [
    "Keep personalInfo, employers, institutions, dates and entry counts identical to the source resume.",
    "Never invent metrics, skills, tools or certifications that the source resume does not support.",
    "Rewrite, reorder and trim bullet text freely; keep descriptionStyles the same length as description.",
    "Inline HTML in descriptions is limited to <strong>, <em>, <u> and <a>.",
    "Keep existing ids and sectionMeta from the source; omit sectionMeta on new resumes to get defaults.",
    "Keep each work entry's condensed flag as in the source; it only controls how the entry is laid out.",
]


#: Facts about the posting kept beside the job and inside its keywords.
JOB_DETAIL_FIELDS: tuple[str, ...] = ("company", "role", "country", "location")


class JobKeywords(BaseModel):
    """Requirements the agent extracted from a job description."""

    model_config = ConfigDict(extra="allow")

    company: str = ""
    role: str = ""
    country: str = ""
    location: str = ""
    required_skills: list[str] = Field(default_factory=list)
    preferred_skills: list[str] = Field(default_factory=list)
    experience_requirements: list[str] = Field(default_factory=list)
    education_requirements: list[str] = Field(default_factory=list)
    key_responsibilities: list[str] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)
    experience_years: int | None = None
    seniority_level: str | None = None


def guard(fn: Callable[P, Awaitable[R]]) -> Callable[P, Awaitable[R]]:
    """Map retryable database contention to a tool error."""

    @functools.wraps(fn)
    async def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        try:
            return await fn(*args, **kwargs)
        except DatabaseBusyError as e:
            raise ToolError("Database is busy. Retry the same call.") from e
        except ResumeNotFoundError as e:
            raise ToolError("Resume not found.") from e

    return wrapper


async def require_resume(resume_id: str) -> dict[str, Any]:
    resume = await db.get_resume(resume_id)
    if not resume:
        raise ToolError(f"Resume not found: {resume_id}")
    return resume


async def require_job(job_id: str) -> dict[str, Any]:
    job = await db.get_job(job_id)
    if not job:
        raise ToolError(f"Job not found: {job_id}")
    return job


def require_structured(resume: dict[str, Any]) -> dict[str, Any]:
    data = _get_original_resume_data(resume)
    if not data:
        raise ToolError(
            "Resume has no structured data yet. Read its source_markdown with "
            "get_resume, then save structured data with update_resume."
        )
    return data


def require_valid_structured(resume: dict[str, Any]) -> dict[str, Any]:
    """Structured data that passes the schema, else a stable tool error (details are logged)."""
    data = require_structured(resume)
    try:
        ResumeData.model_validate(normalize_resume_data(dict(data)))
    except (ValueError, TypeError, AttributeError) as e:
        logger.error(
            "Stored data of %s does not match the schema: %s", resume["resume_id"], e
        )
        raise ToolError(
            "This resume's stored data is invalid. Rewrite it with update_resume, "
            "or open it in the builder and save it again."
        ) from e
    return data


async def read_document_bytes(path: Path) -> bytes:
    """Read a local file, refusing anything over MAX_DOCUMENT_BYTES.

    Reads at most one byte past the cap from a single opened handle, so a file
    that grows or is swapped after any earlier size check is never loaded in full.
    """

    def read() -> bytes:
        with path.open("rb") as handle:
            return handle.read(MAX_DOCUMENT_BYTES + 1)

    try:
        content = await anyio.to_thread.run_sync(read)
    except OSError as e:
        logger.error("Could not read %s: %s", path, e)
        raise ToolError("Could not read this document.") from e
    if len(content) > MAX_DOCUMENT_BYTES:
        raise ToolError("File too large. Maximum size is 4MB.")
    return content


def ensure_within_size_limit(data: dict[str, Any]) -> None:
    if len(json.dumps(data, ensure_ascii=False)) > MAX_SOURCE_CHARACTERS:
        raise ToolError(f"Resume exceeds {MAX_SOURCE_CHARACTERS} characters.")


def canonical(resume_data: ResumeData) -> dict[str, Any]:
    data = ResumeData.model_validate(
        normalize_resume_data(resume_data.model_dump(mode="json"))
    ).model_dump(mode="json")
    ensure_within_size_limit(data)
    return data


def clean_title(title: str | None) -> str | None:
    cleaned = (title or "").strip()[:MAX_TITLE_LENGTH]
    return cleaned or None


def summary(resume: dict[str, Any]) -> dict[str, Any]:
    return {
        "resume_id": resume["resume_id"],
        "title": resume.get("title"),
        "is_master": resume.get("is_master", False),
        "is_default_master": resume.get("is_default_master", False),
        "parent_id": resume.get("parent_id"),
        "processing_status": resume.get("processing_status"),
        "updated_at": resume.get("updated_at"),
    }


def job_view(job: dict[str, Any]) -> dict[str, Any]:
    country = job_country(job)
    return {
        "job_id": job["job_id"],
        "content": job.get("content"),
        "company": job.get("company"),
        "role": job.get("role"),
        "country": country,
        "location": job.get("location"),
        # What a recruiter in that country expects; null until the country is known.
        "country_guide": country_guide(country).model_dump() if country else None,
        "job_keywords": job.get("job_keywords"),
        "source_url": job.get("source_url"),
        # ISO 639-1 code of the posting's language, and its English version if stored.
        "language": job.get("language"),
        "translation": job.get("translation"),
        "created_at": job.get("created_at"),
    }


def fit_from_template_settings(stored: dict[str, Any] | None) -> PageFitSettings | None:
    """A resume's saved formatting as print settings; None when it has none or it is unusable."""
    if not stored:
        return None
    margins = stored.get("margins") or {}
    spacing = stored.get("spacing") or {}
    font = stored.get("fontSize") or {}
    values = {
        "template": stored.get("template"),
        "pageSize": stored.get("pageSize"),
        "marginTop": margins.get("top"),
        "marginBottom": margins.get("bottom"),
        "marginLeft": margins.get("left"),
        "marginRight": margins.get("right"),
        "sectionSpacing": spacing.get("section"),
        "itemSpacing": spacing.get("item"),
        "lineHeight": spacing.get("lineHeight"),
        "fontSize": font.get("base"),
        "headerScale": font.get("headerScale"),
        "headerFont": font.get("headerFont"),
        "bodyFont": font.get("bodyFont"),
        "compactMode": stored.get("compactMode"),
        "showContactIcons": stored.get("showContactIcons"),
        "accentColor": stored.get("accentColor"),
    }
    try:
        return PageFitSettings(**{k: v for k, v in values.items() if v is not None})
    except ValidationError:
        logger.warning("Stored template settings are not valid print settings")
        return None


async def resume_job(
    resume: dict[str, Any], job_id: str | None
) -> dict[str, Any] | None:
    """The given job, else the one a tailored resume was saved for."""
    if job_id is None:
        improvement = await db.get_improvement_by_tailored_resume(resume["resume_id"])
        job_id = improvement["job_id"] if improvement else None
    return await db.get_job(job_id) if job_id else None


async def default_print_settings(
    resume: dict[str, Any], job: dict[str, Any] | None
) -> PageFitSettings:
    """Print settings when the caller passes none.

    The formatting the user chose in the builder wins. A resume never formatted
    there prints on the paper size of its job's country (Letter in the US, A4
    in Germany).
    """
    saved = fit_from_template_settings(resume.get("template_settings"))
    if saved is not None:
        return saved
    guide = find_country(job_country(job)) if job else None
    return PageFitSettings(pageSize=guide.page_size) if guide else PageFitSettings()


def country_max_pages(job: dict[str, Any] | None) -> int | None:
    """The longest a resume written for ``job`` may be; None without a job."""
    return max_pages_for(job)


def tailored_template_settings(
    source: dict[str, Any], job: dict[str, Any]
) -> dict[str, Any] | None:
    """Formatting for a new tailored resume: the source's, on the country's paper size.

    It takes the layout that fits the job's country unless the source already
    uses another layout the builder offers: a choice the user made stands.
    """
    settings_ = copy.deepcopy(source.get("template_settings")) or None
    guide = find_country(job_country(job))
    chosen = (settings_ or {}).get("template")
    if settings_ is not None and chosen not in OFFERED_LAYOUTS:
        settings_["template"] = recommended_layout(job)
    if guide is None:
        return settings_
    if settings_ is None:
        settings_ = TemplateSettings().model_dump()
        settings_["template"] = recommended_layout(job)
    settings_["pageSize"] = guide.page_size
    return settings_


def keyword_updates(content: str, keywords: JobKeywords) -> dict[str, Any]:
    # Scoring reads only these three lists; an empty payload would still be cached
    # as truthy and score every resume 0% instead of reporting missing keywords.
    terms = (*keywords.required_skills, *keywords.preferred_skills, *keywords.keywords)
    if not any(term.strip() for term in terms):
        raise ToolError(
            "keywords must include at least one of required_skills, "
            "preferred_skills or keywords."
        )
    updates: dict[str, Any] = {
        "job_keywords": keywords.model_dump(),
        "job_keywords_hash": _hash_job_content(content),
    }
    for field in JOB_DETAIL_FIELDS:
        value = getattr(keywords, field).strip()
        if value:
            updates[field] = value
    return updates


def with_job_details(
    keywords: JobKeywords, details: dict[str, Any | None]
) -> JobKeywords:
    """``keywords`` with its blank company, role, country and location filled from ``details``.

    Title match is scored on ``job_keywords["role"]``, so a role known only as a
    tool argument or from the stored job has to be copied into the keywords.
    """
    filled = {
        field: value.strip()
        for field in JOB_DETAIL_FIELDS
        if not getattr(keywords, field).strip()
        and isinstance(value := details.get(field), str)
        and value.strip()
    }
    return keywords.model_copy(update=filled) if filled else keywords


def diff_paths(a: Any, b: Any, path: str = "") -> list[str]:
    if isinstance(a, dict) and isinstance(b, dict):
        out: list[str] = []
        for key in sorted(set(a) | set(b), key=str):
            child = f"{path}.{key}" if path else str(key)
            if key in a and key in b:
                out.extend(diff_paths(a[key], b[key], child))
            else:
                out.append(child)
        return out
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        out = []
        for i, (x, y) in enumerate(zip(a, b)):
            out.extend(diff_paths(x, y, f"{path}[{i}]"))
        return out
    return [] if a == b else [path or "<root>"]


def tailoring_report(
    original: dict[str, Any], candidate: dict[str, Any], *, cut: bool = False
) -> dict[str, Any]:
    """Run the same preservation checks as improve/confirm.

    With ``cut`` the candidate may leave things out (see ``resume_cut``): the
    source is first cut down to what the candidate kept, by deletion only, and
    every check then runs against that. The result says what was left out.
    """
    violations: list[str] = []
    report: dict[str, Any] = {}
    if cut:
        original, report["cuts"] = cut_source(original, candidate)
    repaired = ResumeData.model_validate(
        finalize_ai_resume(original, candidate, allow_appended_rows=True)
    ).model_dump()
    if repaired != candidate:
        paths = diff_paths(candidate, repaired)
        violations.append(
            "preservation repairs required at: " + ", ".join(paths[:MAX_DIFF_PATHS])
        )
        report["repaired_resume_data"] = repaired
    try:
        _validate_confirm_payload(original, candidate, allow_appended_rows=True)
    except ValueError as e:
        violations.append(str(e))
    changed = diff_paths(original, candidate)
    return {
        "valid": not violations,
        "violations": violations,
        "grounding_warnings": grounding_review_warnings(original, candidate),
        "changed_fields": changed[:MAX_DIFF_PATHS],
        "changed_field_count": len(changed),
        **report,
    }


def render_failed_message() -> str:
    return (
        "PDF rendering failed. Make sure the Resume Story frontend is running "
        f"at {settings.frontend_base_url} and can reach the backend."
    )


async def render_pdf(resume_id: str, fit: PageFitSettings) -> bytes:
    """The exact bytes GET /resumes/{id}/pdf returns for these settings."""
    return await render_resume_pdf(
        resume_print_url(resume_id, fit), fit.pageSize, margins=print_margins(fit)
    )


def keyword_score(
    data: dict[str, Any], job_keywords: dict[str, Any], master: dict[str, Any]
) -> dict[str, Any]:
    match = calculate_keyword_match(data, job_keywords)
    gaps = analyze_keyword_gaps(job_keywords, data, master)
    ats = compute_ats_score(
        refined_resume=data,
        job_keywords=job_keywords,
        keyword_match_percentage=match,
        missing_keywords=gaps.non_injectable_keywords,
        injectable_keywords=gaps.injectable_keywords,
    )
    return {"keyword_match_percentage": round(match, 1), **ats}


async def store_tailored_resume(
    source: dict[str, Any],
    job: dict[str, Any],
    candidate: dict[str, Any],
    title: str | None,
    track_application: bool,
    applied: bool = True,
) -> dict[str, Any]:
    """Save a validated tailored resume, link it to the job and put it on the tracker.

    The job's saved card takes the new resume and moves to Applied; a job with
    no card gets one there. With ``applied`` false the card stays in Saved: the
    resume was written before the user decided to send it.
    """
    source_id = source["resume_id"]
    title = clean_title(title) or clean_title(job.get("role"))
    # The builder's last ATS score, as stored when preview confirmation saves a resume.
    ats_record: dict[str, Any] | None = None
    job_keywords = _cached_job_keywords(job)
    if job_keywords:
        try:
            ats_record = _score_tailored_data(
                candidate,
                job_keywords,
                await _grounding_master_data(source) or candidate,
            )
        except Exception:  # noqa: BLE001 - the score is recalculable, never block the save
            logger.warning("ATS score at save failed", exc_info=True)
    tailored = await db.create_tailored_resume(
        request_id=str(uuid4()),
        original_resume_id=source_id,
        job_id=job["job_id"],
        resume_fields={
            "content": json.dumps(candidate, indent=2),
            "content_type": "json",
            "filename": f"tailored_{source.get('filename') or 'resume'}",
            "is_master": False,
            "parent_id": source_id,
            "processed_data": candidate,
            "processing_status": "ready",
            "title": title,
            "template_settings": tailored_template_settings(source, job),
        },
        improvements=generate_improvements(job.get("job_keywords") or {}),
        ats_score=ats_record,
    )
    result = {**summary(tailored), "ats_score": ats_record}
    if track_application:
        try:
            application = await db.create_application(
                job_id=job["job_id"],
                resume_id=tailored["resume_id"],
                master_resume_id=source_id,
                status="applied" if applied else "saved",
                company=job.get("company"),
                role=title or job.get("role"),
            )
            result["application_id"] = application["application_id"]
            result["application_status"] = application["status"]
        except Exception as e:  # noqa: BLE001 - tracker is non-critical
            logger.warning("Failed to create tracker application: %s", e)
    return result
