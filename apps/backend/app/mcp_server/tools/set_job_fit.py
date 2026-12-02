from typing import Any

from mcp.server.mcpserver.exceptions import ToolError

from app.database import db
from app.mcp_server.tools._shared import guard, job_country, require_job
from app.routers.resumes import _get_original_resume_data, _scorable_job_keywords
from app.schemas.fit import FitJudgement
from app.services.job_fit import (
    ASSESSMENT_KEY,
    build_assessment,
    check_judgements,
    fit_report,
    master_text,
)


@guard
async def set_job_fit(job_id: str, requirements: list[FitJudgement]) -> dict[str, Any]:
    """Save your verdict on each thing a posting asks for, judged against the master CV. It becomes the fit the user sees, in place of the word match.

    The word match only finds the posting's exact words, so it calls a requirement
    missing when the CV shows it in other words. You decide instead. List each
    thing the posting asks of the person once, named in a few of the posting's
    own words (at most 120 characters). kind is "required" (the posting says the
    person must have it), "preferred" (nice to have) or "other" (what the person
    will do in the role, and anything unmarked). verdict is "shown" (the CV shows
    that experience, in whatever words), "partly" (a part of it, or something
    close) or "missing". "shown" and "partly" need evidence: a sentence of the
    master CV or a part of one (get_career_file, master_cv.content), copied word
    for word, at most 300 characters. It is looked up there, and nothing is saved
    while it cannot be found. "partly" also needs a note on what is missing; write
    notes to the user ("you", "your CV"), who reads them on their page. When in
    doubt take the lower verdict. The result lists the requirements under
    strong, partly and gaps (the name is in keyword); a required one that is
    missing keeps the band below "strong". Calling it again replaces the earlier
    verdicts for this job.
    """
    job = await require_job(job_id)
    master = await db.get_master_resume()
    if master is None:
        raise ToolError("There is no master resume yet.")
    resume_data = _get_original_resume_data(master)
    problems = check_judgements(requirements, master_text(master, resume_data))
    if problems:
        raise ToolError(
            "The fit was not saved. Fix these and call it again:\n- "
            + "\n- ".join(problems)
        )
    assessment = build_assessment(requirements, master["resume_id"])
    updated = await db.update_job(job_id, {ASSESSMENT_KEY: assessment}) or job
    report = fit_report(resume_data, _scorable_job_keywords(updated), assessment)
    return {
        "job_id": job_id,
        "resume_id": master["resume_id"],
        "company": updated.get("company"),
        "role": updated.get("role"),
        "country": job_country(updated),
        **report.model_dump(),
    }
