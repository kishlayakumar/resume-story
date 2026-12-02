"""Answers to recruiter questions, the home overview and country conventions."""

import logging
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from app.database import MAX_MASTER_RESUMES, DatabaseBusyError, db
from app.schemas.agent import AgentRun, run_of
from app.schemas.answers import (
    MAX_ANSWERS_PER_SCOPE,
    AboutYouFact,
    AnswerCreate,
    AnswerListResponse,
    AnswerResponse,
    AnswersSave,
    AnswerUpdate,
    CountryListResponse,
    OverviewApplication,
    OverviewResponse,
)
from app.services import agent_runner, agent_tasks
from app.services import answers as answers_service
from app.services.answers import TooManyAnswersError
from app.services.country_guide import find_country, list_countries

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Answers"])


def _country(application: dict[str, Any]) -> dict[str, str | None]:
    """The job's country and its ISO code, read from the location when the job has no country."""
    found = find_country(application.get("country")) or find_country(
        application.get("location")
    )
    return {
        "country": application.get("country") or (found.name if found else None),
        "country_code": found.code if found else None,
    }


async def _answers_run(resume_id: str | None) -> AgentRun | None:
    """The last hand-over of this list's empty answers; the page works without it."""
    try:
        return run_of(
            await agent_tasks.current(
                "write_answers", resume_id or agent_runner.REUSABLE_ANSWERS
            )
        )
    except DatabaseBusyError:
        raise
    except Exception as e:  # noqa: BLE001 - status only
        logger.warning("Failed to load the agent's task for the answers: %s", e)
        return None


async def _require_resume(resume_id: str | None) -> None:
    if resume_id is not None and not await db.get_resume(resume_id):
        raise HTTPException(status_code=404, detail="Resume not found.")


@router.get("/answers", response_model=AnswerListResponse)
async def list_answers(
    resume_id: str | None = Query(default=None),
) -> AnswerListResponse:
    """The answers of one application, or the reusable ones without ``resume_id``."""
    about_you: list[dict[str, Any]] = []
    try:
        if resume_id is None:
            rows = await answers_service.list_reusable_answers(db)
        else:
            resume = await db.get_resume(resume_id)
            if not resume:
                raise HTTPException(status_code=404, detail="Resume not found.")
            rows, about_you = await answers_service.list_application_answers(
                db, resume_id, start_with_job_questions=not resume.get("is_master")
            )
    except (DatabaseBusyError, HTTPException):
        raise
    except Exception as e:
        logger.error("Failed to list answers: %s", e)
        raise HTTPException(
            status_code=500, detail="Failed to load answers. Please try again."
        )
    return AnswerListResponse(
        resume_id=resume_id,
        items=[AnswerResponse(**row) for row in rows],
        about_you=[AboutYouFact(**fact) for fact in about_you],
        agent_run=await _answers_run(resume_id),
    )


@router.put("/answers", response_model=AnswerListResponse)
async def save_answers(request: AnswersSave) -> AnswerListResponse:
    """Add or update several answers; ``replace`` drops the ones left out."""
    await _require_resume(request.resume_id)
    try:
        rows = await answers_service.save_answers(
            db, request.resume_id, request.items, replace=request.replace
        )
    except TooManyAnswersError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except DatabaseBusyError:
        raise
    except Exception as e:
        logger.error("Failed to save answers: %s", e)
        raise HTTPException(
            status_code=500, detail="Failed to save answers. Please try again."
        )
    return AnswerListResponse(
        resume_id=request.resume_id, items=[AnswerResponse(**row) for row in rows]
    )


@router.post("/answers", response_model=AnswerResponse)
async def create_answer(request: AnswerCreate) -> AnswerResponse:
    """Add one question to an application or to the reusable set."""
    await _require_resume(request.resume_id)
    try:
        stored = (
            await answers_service.list_reusable_answers(db)
            if request.resume_id is None
            else await db.list_answers(request.resume_id)
        )
        if len(stored) >= MAX_ANSWERS_PER_SCOPE:
            raise HTTPException(
                status_code=422,
                detail=f"At most {MAX_ANSWERS_PER_SCOPE} answers fit in one list.",
            )
        before = {row["answer_id"] for row in stored}
        rows = await db.save_answers(
            request.resume_id, answers_service.to_rows([request]), replace=False
        )
    except (DatabaseBusyError, HTTPException):
        raise
    except Exception as e:
        logger.error("Failed to add an answer: %s", e)
        raise HTTPException(
            status_code=500, detail="Failed to add the question. Please try again."
        )
    # The same question asked twice updates its row; a new one is the added row.
    folded = " ".join(request.question.casefold().split())
    row = next(
        (row for row in rows if row["answer_id"] not in before),
        None,
    ) or next(
        row for row in rows if " ".join(row["question"].casefold().split()) == folded
    )
    return AnswerResponse(**row)


@router.patch("/answers/{answer_id}", response_model=AnswerResponse)
async def update_answer(answer_id: str, request: AnswerUpdate) -> AnswerResponse:
    """Edit one answer. Saving text marks it ready unless a status is given."""
    updates = request.model_dump(exclude_none=True)
    if "answer" in updates:
        updates["answer"] = updates["answer"].strip()
        if not updates["answer"]:
            updates["status"] = "needs_input"
        elif "status" not in updates:
            updates["status"] = "ready"
    try:
        row = await db.update_answer(answer_id, updates)
    except DatabaseBusyError:
        raise
    except Exception as e:
        logger.error("Failed to update answer %s: %s", answer_id, e)
        raise HTTPException(
            status_code=500, detail="Failed to save the answer. Please try again."
        )
    if row is None:
        raise HTTPException(status_code=404, detail="Answer not found.")
    return AnswerResponse(**row)


@router.delete("/answers/{answer_id}", status_code=204)
async def delete_answer(answer_id: str) -> None:
    """Remove one question and its answer."""
    try:
        deleted = await db.delete_answer(answer_id)
    except DatabaseBusyError:
        raise
    except Exception as e:
        logger.error("Failed to delete answer %s: %s", answer_id, e)
        raise HTTPException(
            status_code=500, detail="Failed to delete the answer. Please try again."
        )
    if not deleted:
        raise HTTPException(status_code=404, detail="Answer not found.")


@router.get("/overview", response_model=OverviewResponse)
async def get_overview() -> OverviewResponse:
    """The home page's data: each application with its job, score and answers."""
    try:
        applications = await db.list_applications_overview()
        by_scope = await db.count_answers()
        if None not in by_scope:
            # First visit: the standard questions exist from here on.
            await answers_service.list_reusable_answers(db)
            by_scope = await db.count_answers()
    except DatabaseBusyError:
        raise
    except Exception as e:
        logger.error("Failed to load the overview: %s", e)
        raise HTTPException(
            status_code=500,
            detail="Failed to load your applications. Please try again.",
        )
    return OverviewResponse(
        max_master_resumes=MAX_MASTER_RESUMES,
        faq=answers_service.counts(by_scope.get(None)),
        applications=[
            OverviewApplication(
                **{**application, **_country(application)},
                # A saved job has no resume yet; None is the key of the reusable answers.
                answers=answers_service.counts(
                    by_scope.get(application["resume_id"])
                    if application["resume_id"]
                    else None
                ),
            )
            for application in applications
        ],
    )


@router.get("/countries", response_model=CountryListResponse)
async def get_countries() -> CountryListResponse:
    """Resume and salary conventions for every country on file."""
    return CountryListResponse(countries=list_countries())
