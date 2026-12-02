from typing import Any

from mcp.server.mcpserver.exceptions import ToolError

from app.database import db
from app.mcp_server.tools._shared import guard, require_resume
from app.schemas.answers import AnswerItem
from app.services import answers as answers_service
from app.services.answers import TooManyAnswersError


@guard
async def save_answers(
    answers: list[AnswerItem],
    resume_id: str | None = None,
    replace: bool = False,
) -> dict[str, Any]:
    """Store answers to recruiter questions: for one application (resume_id of the tailored resume), or the user's reusable answers (no resume_id).

    Each answer has question, answer and status: ready for a fact from the resume or one the
    user gave you, draft for anything you estimated (a market salary range), needs_input with
    an empty answer for what only the user knows. An answer with the same key (reusable
    answers: see get_answers) or the same question overwrites the stored one; others are
    added. replace true also removes stored answers you left out.
    """
    if resume_id is not None:
        await require_resume(resume_id)
    if not answers and not replace:
        raise ToolError("answers must not be empty.")
    try:
        rows = await answers_service.save_answers(
            db, resume_id, answers, replace=replace
        )
    except TooManyAnswersError as e:
        raise ToolError(str(e)) from e
    return {"resume_id": resume_id, "answers": rows}
