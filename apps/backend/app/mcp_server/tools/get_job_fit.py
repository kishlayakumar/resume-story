from typing import Any

from mcp.server.mcpserver.exceptions import ToolError

from app.database import db
from app.mcp_server.tools._shared import (
    guard,
    job_country,
    require_job,
    require_resume,
    require_structured,
)
from app.routers.resumes import _scorable_job_keywords
from app.services.job_fit import ASSESSMENT_KEY, fit_report


@guard
async def get_job_fit(job_id: str, resume_id: str | None = None) -> dict[str, Any]:
    """How well a resume covers a job, before tailoring: match_percentage, what is strong and where the gaps are.

    resume_id defaults to the master resume. judged says which report this is.
    False: a plain word match, which only finds the posting's exact words and so
    reads low for a CV that says the same in other words. Do not show it to the
    user as their fit: judge each requirement against the master CV and save your
    verdicts with set_job_fit. True: the verdicts saved that way, with the line
    of the CV behind each one (strong, partly, gaps). Show the user the
    percentage, the strong points and the gaps, then ask about each gap: if they
    have that experience, record it with save_career_questions and write it into
    the master resume; if not, it stays a gap and is never claimed. The job needs
    keywords (add_job with keywords, or set_job_keywords) or a judged fit.
    """
    job = await require_job(job_id)
    resume = (
        await require_resume(resume_id) if resume_id else await db.get_master_resume()
    )
    if resume is None:
        raise ToolError("There is no master resume yet.")
    report = fit_report(
        require_structured(resume),
        _scorable_job_keywords(job),
        # The verdicts are about the master CV, not about a resume cut from it.
        job.get(ASSESSMENT_KEY) if resume.get("is_master") else None,
    )
    if not report.available:
        raise ToolError(
            "This job has no keywords yet. Extract them and call set_job_keywords."
        )
    return {
        "job_id": job_id,
        "resume_id": resume["resume_id"],
        "company": job.get("company"),
        "role": job.get("role"),
        "country": job_country(job),
        **report.model_dump(),
    }
