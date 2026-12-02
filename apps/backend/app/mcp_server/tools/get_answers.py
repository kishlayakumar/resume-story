from typing import Any

from app.database import db
from app.mcp_server.tools._shared import guard, require_resume
from app.services.answers import list_application_answers, list_reusable_answers


@guard
async def get_answers(resume_id: str | None = None) -> dict[str, Any]:
    """Answers to what a recruiter asks. Each question lives where its answer is decided.

    Without resume_id: the reusable answers to what a recruiter asks in a call whatever
    the job (tell me about yourself, why are you leaving, what do you want next).
    With a tailored resume's id: that application's answers, which start with what
    depends on the job and its country (salary expectation, right to work, why this
    role). about_you then holds the facts about the user that are part of the master
    CV (notice period, current compensation, relocation, work mode, languages): read
    them, never ask for them again here, and change them with save_career_questions.

    status is ready (the user can paste it), draft (written for the user to check) or
    needs_input (only the user knows: ask them, never guess). from_master marks a row
    that shows the master CV's answer.
    """
    if resume_id is None:
        return {"resume_id": None, "answers": await list_reusable_answers(db)}
    resume = await require_resume(resume_id)
    rows, about_you = await list_application_answers(
        db, resume_id, start_with_job_questions=not resume.get("is_master")
    )
    return {"resume_id": resume_id, "answers": rows, "about_you": about_you}
