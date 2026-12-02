from typing import Any

from app.database import db
from app.mcp_server.tools._shared import guard, require_resume, summary
from app.routers.resumes import _serialize_interview_prep
from app.schemas import InterviewPrepData


@guard
async def set_interview_prep(
    resume_id: str, interview_prep: InterviewPrepData
) -> dict[str, Any]:
    """Store interview preparation you wrote for a tailored resume, so the user can read it on the application's page.

    role_fit_analysis: why the user fits, in short points. resume_questions and
    project_follow_ups: likely questions, each with an answer the user could give
    aloud (first person, from the master CV only) and suggested_answer_points, the
    two to four facts to remember. skill_gaps: what the job asks that the resume
    does not show, why it matters and how to prepare. talking_points: stories to
    tell. company_research: what you read about the employer on the web, each
    note with the source address of the page; leave it empty when you cannot
    search, and never write a note from memory. questions_to_ask: what the user
    can ask the interviewer. About the user, use only facts from the resume, the
    career file and the job.
    """
    await require_resume(resume_id)
    return summary(
        await db.update_resume(
            resume_id, {"interview_prep": _serialize_interview_prep(interview_prep)}
        )
    )
