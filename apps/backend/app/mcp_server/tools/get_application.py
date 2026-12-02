from typing import Any

from mcp.server.mcpserver.exceptions import ToolError

from app.database import db
from app.mcp_server.tools._shared import guard, job_view
from app.routers.resumes import _get_original_resume_data, _scorable_job_keywords
from app.services.job_fit import ASSESSMENT_KEY, fit_report


@guard
async def get_application(application_id: str) -> dict[str, Any]:
    """One tracker card with its job, its timeline (notes, replies, moves), the fit of the master resume and any rejection details.

    has_resume is false while the job is saved and no resume has been tailored for it.
    fit.judged is false while the fit is only a word match (see get_job_fit).
    """
    application = await db.get_application(application_id)
    if not application:
        raise ToolError(f"Application not found: {application_id}")
    job = await db.get_job(application["job_id"])
    resume = await db.get_resume(application["resume_id"])
    master = resume if resume and resume.get("is_master") else None
    if master is None and application.get("master_resume_id"):
        master = await db.get_resume(application["master_resume_id"])
    master = master or await db.get_master_resume()
    fit = fit_report(
        _get_original_resume_data(master) if master else None,
        _scorable_job_keywords(job) if job else None,
        job.get(ASSESSMENT_KEY) if job else None,
    )
    return {
        **application,
        "has_resume": bool(resume) and not resume.get("is_master"),
        "job": job_view(job) if job else None,
        "fit": fit.model_dump(),
        "events": await db.list_application_events(application_id),
    }
