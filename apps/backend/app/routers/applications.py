"""Kanban application-tracker endpoints."""

import logging
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, HTTPException

from app.ai_budget import AIOperationDeadlineExceeded, AIOperationRoute
from app.ai_limits import MAX_JOB_CHARACTERS, PromptSizeError, require_source_size
from app.config_cache import get_content_language
from app.database import DatabaseBusyError, db
from app.llm import AGENT_PROVIDER, complete, get_llm_config
from app.schemas import (
    APPLICATION_STATUS_ORDER,
    ApplicationActionResponse,
    ApplicationDetailResponse,
    ApplicationListResponse,
    ApplicationResponse,
    ApplicationUpdate,
    BulkDelete,
    BulkStatusUpdate,
    GenerateContentResponse,
    ManualApplicationCreate,
)
from app.schemas.agent import run_of
from app.schemas.applications import (
    ApplicationEventCreate,
    ApplicationEventResponse,
    ApplicationEventResult,
    ApplicationJob,
    InsightsResponse,
    JobTranslation,
)
from app.services import agent_runner, agent_tasks
from app.services import answers as answers_service
from app.services import insights as insights_service
from app.services.country_guide import find_country
from app.services.cover_letter import generate_follow_up_email
from app.services.improver import extract_job_keywords
from app.services.job_fit import ASSESSMENT_KEY, fit_report
from app.services.language import detect_language, language_name
from app.services.queue_worker import extract_job_details
from app.services.reply_signals import (
    ReplySignal,
    classify_reply,
    rejection_stage_for,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/applications", tags=["Application Tracker"])
# Model-backed card actions share the AI operation budget: 504 on timeout and
# 422 on oversized input, like the other AI endpoints. Card CRUD stays on the
# plain router.
ai_router = APIRouter(
    route_class=AIOperationRoute, prefix="/applications", tags=["Application Tracker"]
)
insights_router = APIRouter(tags=["Application Tracker"])

AGENT_MODE_DETAIL = (
    "In agent mode your coding agent does this. Copy the prompt from the page."
)


def _agent_mode() -> bool:
    """True when the user's coding agent does the AI work and the app calls no model."""
    try:
        return get_llm_config().provider == AGENT_PROVIDER
    except Exception:  # noqa: BLE001 - an unreadable config means no model either way
        return False


def _group_by_status(
    applications: list[dict[str, Any]],
) -> dict[str, list[ApplicationResponse]]:
    """Group a flat list into the seven columns (all keys always present).

    A row with an unknown status can't be represented by the enum-backed
    ``ApplicationResponse``; rather than 500 the whole board we skip it (the
    board only renders the seven known columns) and log it.
    """
    columns: dict[str, list[ApplicationResponse]] = {
        s: [] for s in APPLICATION_STATUS_ORDER
    }
    for app in applications:
        status = app.get("status")
        if status not in columns:
            logger.warning("Skipping application with unknown status %r", status)
            continue
        columns[status].append(ApplicationResponse(**app))
    return columns


@router.get("", response_model=ApplicationListResponse)
async def list_applications() -> ApplicationListResponse:
    """List all applications grouped by status column."""
    try:
        applications = await db.list_applications()
    except DatabaseBusyError:
        raise
    except Exception as e:
        logger.error("Failed to list applications: %s", e)
        raise HTTPException(
            status_code=500, detail="Failed to load applications. Please try again."
        )
    return ApplicationListResponse(columns=_group_by_status(applications))


@router.post("", response_model=ApplicationResponse)
async def create_application(request: ManualApplicationCreate) -> ApplicationResponse:
    """Manually add a card from a pasted job description.

    Runs best-effort company/role extraction before opening a transaction, then
    commits the pasted job, its metadata and the card as one operation.
    """
    require_source_size(request.job_description.strip(), MAX_JOB_CHARACTERS)
    resume_id = request.resume_id
    if resume_id is None:
        master = await db.get_master_resume()
        if master is None:
            raise HTTPException(status_code=400, detail="Add your master CV first.")
        resume_id = master["resume_id"]

    company = request.company
    role = request.role
    if not company or not role:
        extracted = await _extract_company_role(request.job_description)
        company = company or extracted.get("company")
        role = role or extracted.get("role")

    metadata: dict[str, Any] = {}
    country = (request.country or "").strip()
    if country:
        # One spelling per country, so "DE", "germany" and "Deutschland" group together.
        known = find_country(country) or (
            find_country(country.upper()) if len(country) == 2 else None
        )
        metadata["country"] = known.name if known else country
    if request.location and request.location.strip():
        metadata["location"] = request.location.strip()
    if request.source_url and request.source_url.strip():
        metadata["source_url"] = request.source_url.strip()
    language = detect_language(request.job_description)
    if language:
        metadata["language"] = language

    try:
        application = await db.create_manual_application(
            content=request.job_description.strip(),
            resume_id=resume_id,
            status=request.status.value,
            company=company,
            role=role,
            notes=request.notes,
            metadata=metadata,
        )
    except DatabaseBusyError:
        raise
    except Exception as e:
        logger.exception("Failed to create manual application")
        raise HTTPException(
            status_code=500,
            detail="Failed to create application. Please try again.",
        ) from e

    if request.status.value == "saved" and not request.resume_id:
        # A posting saved with nothing written for it yet: the agent's work.
        await _hand_to_agent(application["application_id"])
    return ApplicationResponse(**application)


async def _hand_to_agent(application_id: str) -> None:
    """Put a newly saved posting on the agent's queue, in agent mode.

    The agent reads the posting and writes the application's documents. An agent
    session the user has open takes it; with none open, the app starts its own
    agent where that is switched on and possible; otherwise it waits for the next
    session. Never fails the save: the card is stored either way.
    """
    # Imported here: the agent router imports the config router at module load.
    from app.routers.agent import auto_start_enabled

    try:
        if not _agent_mode():
            return
        await agent_tasks.submit(
            "prepare_application",
            subject_id=application_id,
            app_may_start=auto_start_enabled() and agent_runner.available(),
        )
    except Exception as e:  # noqa: BLE001 - the card itself was saved
        logger.error(f"Could not hand application {application_id} to the agent: {e}")


def _job_info(job: dict[str, Any], has_keywords: bool) -> ApplicationJob:
    known = find_country(job.get("country")) or find_country(job.get("location"))
    language = job.get("language")
    return ApplicationJob(
        job_id=job["job_id"],
        content=job.get("content") or "",
        country=job.get("country") or (known.name if known else None),
        country_code=known.code if known else None,
        location=job.get("location"),
        source_url=job.get("source_url"),
        language=language,
        language_name=language_name(language),
        translation=job.get("translation"),
        has_keywords=has_keywords,
    )


async def _master_for(
    application: dict[str, Any], resume: dict[str, Any] | None
) -> dict[str, Any] | None:
    """The master CV a card's job is measured against."""
    if resume and resume.get("is_master"):
        return resume
    master_id = application.get("master_resume_id")
    master = await db.get_resume(master_id) if master_id else None
    return master or await db.get_master_resume()


async def _build_detail(application: dict[str, Any]) -> ApplicationDetailResponse:
    # Imported here: the resumes router imports half the app at module load.
    from app.routers.resumes import (
        _get_original_resume_data,
        _parse_interview_prep,
        _scorable_job_keywords,
    )

    extra: dict[str, Any] = {}
    resume: dict[str, Any] | None = None
    try:
        job = await db.get_job(application["job_id"])
        resume = await db.get_resume(application["resume_id"])
        has_resume = bool(resume) and not resume.get("is_master")
        extra["has_resume"] = has_resume
        extra["events"] = await db.list_application_events(
            application["application_id"]
        )
        if job:
            keywords = _scorable_job_keywords(job)
            extra["job_content"] = job.get("content")
            extra["job"] = _job_info(job, bool(keywords))
            master = await _master_for(application, resume)
            extra["fit"] = fit_report(
                _get_original_resume_data(master) if master else None,
                keywords,
                job.get(ASSESSMENT_KEY),
            )
        if resume and has_resume:
            resume_id = resume["resume_id"]
            extra["resume_title"] = resume.get("title")
            extra["cover_letter"] = resume.get("cover_letter") or None
            extra["interview_prep"] = _parse_interview_prep(
                resume.get("interview_prep"), resume_id=resume_id
            )
            improvement = await db.get_improvement_by_tailored_resume(resume_id)
            score = ((improvement or {}).get("ats_score") or {}).get("score")
            if isinstance(score, dict):
                extra["score"] = score.get("overall_score")
            extra["answers"] = answers_service.counts(
                (await db.count_answers()).get(resume_id)
            )
    except DatabaseBusyError:
        raise
    except Exception as e:
        # Detail is best-effort beyond the card itself; never 500 the page.
        logger.warning(
            "Failed to load detail context for %s: %s",
            application["application_id"],
            e,
        )
    try:
        extra["agent_run"] = run_of(
            await agent_tasks.current(
                "prepare_application", application["application_id"]
            )
        )
        if application["status"] == "rejected":
            extra["rejection_run"] = run_of(
                await agent_tasks.current(
                    "review_rejection", application["application_id"]
                )
            )
    except DatabaseBusyError:
        raise
    except Exception as e:  # noqa: BLE001 - the page works without the agent's status
        logger.warning(
            "Failed to load the agent's task for %s: %s",
            application["application_id"],
            e,
        )
    return ApplicationDetailResponse(**application, resume=resume, **extra)


@router.get("/{application_id}", response_model=ApplicationDetailResponse)
async def get_application_detail(application_id: str) -> ApplicationDetailResponse:
    """A card with its posting, fit report, resume, timeline and answers.

    Tolerates a deleted resume by returning ``resume: null`` rather than 500.
    """
    application = await db.get_application(application_id)
    if application is None:
        raise HTTPException(status_code=404, detail="Application not found")
    return await _build_detail(application)


@router.post("/{application_id}/events", response_model=ApplicationEventResult)
async def add_application_event(
    application_id: str, request: ApplicationEventCreate
) -> ApplicationEventResult:
    """Add a note, or paste a reply from the employer and let the card move.

    A reply that clearly rejects, invites, offers or asks is stored as a reply
    and moves the card to that column. One that only hints is stored with a
    suggested column and the card stays where it is.
    """
    application = await db.get_application(application_id)
    if application is None:
        raise HTTPException(status_code=404, detail="Application not found")
    previous = application["status"]
    reading = (
        ReplySignal()
        if request.kind == "note"
        else classify_reply(request.body, previous)
    )
    kind = "reply" if request.kind == "reply" or reading.signal else "note"
    try:
        event = await db.add_application_event(
            application_id,
            kind=kind,
            body=request.body,
            signal=reading.signal,
            evidence=reading.evidence,
        )
        if event is None:
            raise HTTPException(status_code=404, detail="Application not found")
        moved = bool(reading.confident and reading.status)
        if moved:
            updates: dict[str, Any] = {"status": reading.status}
            if reading.signal == "rejection":
                if not application.get("rejection_stage"):
                    updates["rejection_stage"] = reading.rejection_stage
                if not application.get("rejection_reason"):
                    updates["rejection_reason"] = reading.evidence
            application = await db.update_application(application_id, updates)
            if application is None:
                raise HTTPException(status_code=404, detail="Application not found")
    except (DatabaseBusyError, HTTPException):
        raise
    except Exception as e:
        logger.error("Failed to add an event to %s: %s", application_id, e)
        raise HTTPException(
            status_code=500, detail="Failed to save this entry. Please try again."
        )
    return ApplicationEventResult(
        event=ApplicationEventResponse(**event),
        application=ApplicationResponse(**application),
        moved=moved,
        previous_status=previous if moved else None,
        signal=reading.signal,
        suggested_status=None if moved else reading.status,
        evidence=reading.evidence,
    )


@router.delete(
    "/{application_id}/events/{event_id}", response_model=ApplicationActionResponse
)
async def delete_application_event(
    application_id: str, event_id: str
) -> ApplicationActionResponse:
    """Remove one entry from a card's timeline."""
    try:
        deleted = await db.delete_application_event(application_id, event_id)
    except DatabaseBusyError:
        raise
    except Exception as e:
        logger.error("Failed to delete event %s: %s", event_id, e)
        raise HTTPException(
            status_code=500, detail="Failed to delete this entry. Please try again."
        )
    if not deleted:
        raise HTTPException(status_code=404, detail="Entry not found")
    return ApplicationActionResponse(message="Entry deleted", affected=1)


@router.put("/{application_id}/translation", response_model=ApplicationDetailResponse)
async def set_job_translation(
    application_id: str, request: JobTranslation
) -> ApplicationDetailResponse:
    """Store the posting's English version."""
    application = await db.get_application(application_id)
    if application is None:
        raise HTTPException(status_code=404, detail="Application not found")
    updates: dict[str, Any] = {"translation": request.translation.strip()}
    if request.language:
        updates["language"] = request.language.strip().lower()
    if await db.update_job(application["job_id"], updates) is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return await _build_detail(application)


@router.patch("/bulk", response_model=ApplicationActionResponse)
async def bulk_update_applications(
    request: BulkStatusUpdate,
) -> ApplicationActionResponse:
    """Move many cards to one column."""
    try:
        moved = await db.bulk_update_applications(
            request.application_ids, request.status.value
        )
    except DatabaseBusyError:
        raise
    except Exception as e:
        logger.error("Failed to bulk-update applications: %s", e)
        raise HTTPException(
            status_code=500, detail="Failed to move applications. Please try again."
        )
    return ApplicationActionResponse(
        message=f"Moved {moved} application(s)", affected=moved
    )


@router.patch("/{application_id}", response_model=ApplicationResponse)
async def update_application(
    application_id: str, request: ApplicationUpdate
) -> ApplicationResponse:
    """Update a card (status/position/notes/company/role/applied_at)."""
    updates = request.model_dump(exclude_unset=True)
    # Normalize the enum to its stable string value for the data layer.
    if "status" in updates and updates["status"] is not None:
        updates["status"] = request.status.value
    try:
        if updates.get("status") == "rejected" and "rejection_stage" not in updates:
            current = await db.get_application(application_id)
            if (
                current
                and current["status"] != "rejected"
                and not current.get("rejection_stage")
            ):
                updates["rejection_stage"] = rejection_stage_for(current["status"])
        updated = await db.update_application(application_id, updates)
    except DatabaseBusyError:
        raise
    except Exception as e:
        logger.error("Failed to update application %s: %s", application_id, e)
        raise HTTPException(
            status_code=500, detail="Failed to update application. Please try again."
        )
    if updated is None:
        raise HTTPException(status_code=404, detail="Application not found")
    return ApplicationResponse(**updated)


@router.delete("/{application_id}", response_model=ApplicationActionResponse)
async def delete_application(application_id: str) -> ApplicationActionResponse:
    """Delete a card."""
    try:
        deleted = await db.delete_application(application_id)
    except DatabaseBusyError:
        raise
    except Exception as e:
        logger.error("Failed to delete application %s: %s", application_id, e)
        raise HTTPException(
            status_code=500, detail="Failed to delete application. Please try again."
        )
    if not deleted:
        raise HTTPException(status_code=404, detail="Application not found")
    return ApplicationActionResponse(message="Application deleted", affected=1)


@router.post("/bulk-delete", response_model=ApplicationActionResponse)
async def bulk_delete_applications(request: BulkDelete) -> ApplicationActionResponse:
    """Delete many cards."""
    try:
        deleted = await db.bulk_delete_applications(request.application_ids)
    except DatabaseBusyError:
        raise
    except Exception as e:
        logger.error("Failed to bulk-delete applications: %s", e)
        raise HTTPException(
            status_code=500, detail="Failed to delete applications. Please try again."
        )
    return ApplicationActionResponse(
        message=f"Deleted {deleted} application(s)", affected=deleted
    )


# Statuses whose cards can still get a follow-up, matching the tracker UI.
_AWAITING_REPLY = ("applied", "no_response")


def _days_since(iso_timestamp: str | None, now: datetime) -> int | None:
    """Whole days from ``iso_timestamp`` to ``now``; None if missing or unreadable."""
    if not iso_timestamp:
        return None
    try:
        then = datetime.fromisoformat(iso_timestamp)
    except ValueError:
        return None
    if then.tzinfo is None:
        then = then.replace(tzinfo=timezone.utc)
    return max(0, (now - then).days)


@ai_router.post("/{application_id}/follow-up", response_model=GenerateContentResponse)
async def draft_follow_up(application_id: str) -> GenerateContentResponse:
    """Draft a follow-up email from the card's job, resume and applied date.

    The draft is returned for the user to edit and copy; nothing is saved.
    """
    application = await db.get_application(application_id)
    if application is None:
        raise HTTPException(status_code=404, detail="Application not found")
    if application["status"] not in _AWAITING_REPLY:
        raise HTTPException(
            status_code=400,
            detail="Follow-ups are for applications still waiting on a reply.",
        )
    job = await db.get_job(application["job_id"])
    if job is None or not job.get("content"):
        raise HTTPException(
            status_code=400, detail="This application has no job description."
        )
    resume = await db.get_resume(application["resume_id"])
    resume_data = resume.get("processed_data") if resume else None
    if not resume_data:
        raise HTTPException(
            status_code=400, detail="This application's resume is unavailable."
        )
    require_source_size(job["content"], MAX_JOB_CHARACTERS)
    require_source_size(resume_data)

    try:
        content = await generate_follow_up_email(
            resume_data,
            job["content"],
            company=application.get("company"),
            role=application.get("role"),
            days_since_applied=_days_since(
                application.get("applied_at"), datetime.now(timezone.utc)
            ),
            language=get_content_language(),
        )
    except (DatabaseBusyError, AIOperationDeadlineExceeded, PromptSizeError):
        raise
    except Exception as e:
        logger.error("Follow-up email draft failed: %s", e)
        raise HTTPException(
            status_code=500,
            detail="Failed to draft a follow-up email. Please try again.",
        )
    return GenerateContentResponse(
        content=content, message="Follow-up email drafted successfully"
    )


TRANSLATE_SYSTEM_PROMPT = (
    "You translate job postings into clear English. Keep every requirement, "
    "number, name, product and place. Keep the headings and the list structure. "
    "Translate nothing that is already English. Output the translation only."
)


@ai_router.post("/{application_id}/translate", response_model=ApplicationDetailResponse)
async def translate_job(application_id: str) -> ApplicationDetailResponse:
    """Translate the card's posting into English with the configured model."""
    application = await db.get_application(application_id)
    if application is None:
        raise HTTPException(status_code=404, detail="Application not found")
    if _agent_mode():
        raise HTTPException(status_code=409, detail=AGENT_MODE_DETAIL)
    job = await db.get_job(application["job_id"])
    if job is None or not job.get("content"):
        raise HTTPException(
            status_code=400, detail="This application has no job description."
        )
    require_source_size(job["content"], MAX_JOB_CHARACTERS)
    try:
        translation = await complete(
            prompt=f"Translate this job posting into English:\n\n{job['content']}",
            system_prompt=TRANSLATE_SYSTEM_PROMPT,
            max_tokens=8192,
            temperature=0.2,
        )
    except (DatabaseBusyError, AIOperationDeadlineExceeded, PromptSizeError):
        raise
    except Exception as e:
        logger.error("Job translation failed: %s", e)
        raise HTTPException(
            status_code=500,
            detail="Failed to translate the posting. Please try again.",
        )
    await db.update_job(job["job_id"], {"translation": translation.strip()})
    return await _build_detail(application)


@ai_router.post("/{application_id}/analyse", response_model=ApplicationDetailResponse)
async def analyse_job(application_id: str) -> ApplicationDetailResponse:
    """Extract the posting's requirements with the configured model, for the fit report."""
    from app.routers.resumes import _hash_job_content

    application = await db.get_application(application_id)
    if application is None:
        raise HTTPException(status_code=404, detail="Application not found")
    if _agent_mode():
        raise HTTPException(status_code=409, detail=AGENT_MODE_DETAIL)
    job = await db.get_job(application["job_id"])
    if job is None or not job.get("content"):
        raise HTTPException(
            status_code=400, detail="This application has no job description."
        )
    require_source_size(job["content"], MAX_JOB_CHARACTERS)
    try:
        keywords = await extract_job_keywords(job["content"])
    except (DatabaseBusyError, AIOperationDeadlineExceeded, PromptSizeError):
        raise
    except Exception as e:
        logger.error("Job analysis failed: %s", e)
        raise HTTPException(
            status_code=500,
            detail="Failed to analyse the posting. Please try again.",
        )
    await db.update_job(
        job["job_id"],
        {
            "job_keywords": keywords,
            "job_keywords_hash": _hash_job_content(job["content"]),
        },
    )
    return await _build_detail(application)


@insights_router.get("/insights", response_model=InsightsResponse)
async def get_insights() -> InsightsResponse:
    """What the applications so far say: reply rate, where rejections happen, repeated gaps."""
    try:
        return await insights_service.build_insights(db)
    except DatabaseBusyError:
        raise
    except Exception as e:
        logger.error("Failed to build insights: %s", e)
        raise HTTPException(
            status_code=500, detail="Failed to load insights. Please try again."
        )


async def _extract_company_role(job_description: str) -> dict[str, str | None]:
    """Best-effort company/role extraction for the manual-add path.

    Reuses the cached keyword-extraction pass; falls back to blank (editable)
    on any failure so a flaky LLM never blocks card creation. LLM output isn't
    guaranteed to be a string, so values are type-guarded before ``.strip()``.
    """
    # Reading the posting's own header lines costs nothing and needs no model.
    heuristic = extract_job_details(job_description)
    fallback: dict[str, str | None] = {
        "company": heuristic.get("company") or None,
        "role": heuristic.get("role") or None,
    }
    if _agent_mode():
        return fallback
    try:
        keywords = await extract_job_keywords(job_description)
        raw_company = keywords.get("company")
        raw_role = keywords.get("role")
        return {
            "company": (raw_company.strip() if isinstance(raw_company, str) else "")
            or fallback["company"],
            "role": (raw_role.strip() if isinstance(raw_role, str) else "")
            or fallback["role"],
        }
    except DatabaseBusyError:
        raise
    except Exception as e:
        logger.warning("Company/role extraction failed (manual add): %s", e)
        return fallback
