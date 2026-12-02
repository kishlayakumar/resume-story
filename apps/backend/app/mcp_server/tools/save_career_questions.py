import os
from typing import Any

from mcp.server.mcpserver.exceptions import ToolError

from app.database import db
from app.mcp_server.tools._shared import guard
from app.schemas.profile import (
    MAX_QUESTIONS,
    MAX_WAITING_QUESTIONS,
    ProfileQuestionItem,
)
from app.services.master_cv import sync_answers

#: Set to "off" for a run the app starts to bring the master CV up to date after
#: the user has already been asked: that run may record and mark, never ask.
NEW_QUESTIONS_VARIABLE = "RESUME_STORY_NEW_QUESTIONS"


def _purpose(item: dict[str, Any]) -> str:
    return (item.get("purpose") or "").strip()


def _is_ask(item: dict[str, Any]) -> bool:
    """True for a new question put to the user: no answer with it, and nothing that
    already gives it a reason (a job's gap, a standard fact, an existing question)."""
    return bool(
        (item.get("question") or "").strip()
        and not item.get("question_id")
        and not item.get("key")
        and not item.get("job_id")
        and not (item.get("answer") or "").strip()
        and (item.get("source") or "agent") == "agent"
    )


@guard
async def save_career_questions(questions: list[ProfileQuestionItem]) -> dict[str, Any]:
    """Ask the user a few questions about their career, or record their answers.

    This is a resume tool, so a question must earn its place on a resume. Every
    question you ask carries a purpose: the resume line its answer completes, with
    "__" where the missing fact goes, for example {"topic": "Head of Platform",
    "question": "How many people reported to you as Head of Platform?", "purpose":
    "Led a team of __ engineers across London and Lisbon"}. The user sees the
    purpose under the question. If you cannot write that line, the question does not
    belong here: do not ask for stories, for what went wrong, for how something was
    done, for processes, or for anything that would never be written on a resume
    (those belong to interview preparation, for one job). One fact per question, one
    short sentence, answerable in one line. A question without a purpose is not
    saved, and at most 5 of your questions wait for the user at once: both come
    back under not_saved. When that happens, stop asking.

    Each item adds a question, or updates the one with its question_id, its key or the
    same wording. key names a standard fact about the user that every recruiter asks
    for: current_compensation, notice_period, relocation, work_mode, languages. Record
    those here, not in the recruiter answers: applications read them from the master CV. Give each a topic ("Security", "Projects", an employer). The user
    answers in the app or in chat. Set status "answered" with the answer they gave
    you, "merged" once the answer is written into the master resume, "skipped" if
    they do not want to answer. Write an answer only in the user's own words: never
    answer for them. Every answer is written into the master CV document at once,
    under "Added answers".
    """
    if not questions:
        raise ToolError("Pass at least one question.")
    items = [item.model_dump(exclude_none=True) for item in questions]
    for item in items:
        if item.get("answer") and "status" not in item:
            item["status"] = "answered"
    asking_closed = os.environ.get(NEW_QUESTIONS_VARIABLE) == "off"
    # An ask that does not say which resume line it completes is not a resume question.
    unexplained = [item for item in items if _is_ask(item) and not _purpose(item)]
    items = [item for item in items if item not in unexplained]
    refused: list[str] = []
    rows = await db.save_profile_questions(
        items,
        limit=MAX_QUESTIONS,
        max_waiting=0 if asking_closed else MAX_WAITING_QUESTIONS,
        refused=refused,
    )
    if rows is None:
        raise ToolError(f"The career file holds up to {MAX_QUESTIONS} questions.")
    # An answer is part of the master CV from the moment it is given.
    await sync_answers(db)
    result: dict[str, Any] = {"questions": rows}
    notes: list[str] = []
    if unexplained:
        notes.append(
            "A question without a purpose was not saved. Give each question the resume "
            'line its answer completes, with "__" for the missing fact. If you cannot '
            "write that line, do not ask the question."
        )
    if refused:
        notes.append(
            "The user has already been asked; this run records answers and asks nothing new."
            if asking_closed
            else f"The user already has {MAX_WAITING_QUESTIONS} of your questions waiting. "
            "The rest were not saved. Do not ask more until they have answered or skipped those."
        )
    if notes:
        result["not_saved"] = [item["question"] for item in unexplained] + refused
        result["note"] = " ".join(notes)
    return result
