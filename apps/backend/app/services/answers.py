"""Answers to the questions a recruiter asks.

Each question lives where its answer is decided:

* Facts about the user that hold for every job (notice period, current pay,
  relocation, work mode, languages) are part of the **master CV**
  (``master_cv.ABOUT_YOU_QUESTIONS``). An application shows them; it does not
  ask for them again.
* What depends on the posting and its country (salary expectation, right to
  work, why this role, why the user fits it, and why they want to move when the
  job is in another country) is asked on **each application**
  (``job_questions``).
* What a recruiter asks in a call whatever the job (tell me about yourself, why
  are you leaving) is the **reusable** list (``INTERVIEW_QUESTIONS``): answered
  once, reused on every application.

The reusable list and the per-application lists share one table.
"""

from typing import Any

from app.database import Database
from app.schemas.answers import (
    MAX_ANSWERS_PER_SCOPE,
    AnswerCounts,
    AnswerItem,
)
from app.services import master_cv
from app.services.country_guide import find_country
from app.services.master_cv import ABOUT_YOU_KEYS
from app.services.resume_layout import job_country

#: What a recruiter asks in a screening call or an interview, whatever the job.
#: The key is stable; the web app translates the question by it.
INTERVIEW_QUESTIONS: tuple[tuple[str, str], ...] = (
    ("about_yourself", "Tell me about yourself."),
    ("reason_for_leaving", "Why are you looking to leave your current role?"),
    ("next_role", "What are you looking for in your next role?"),
    ("management_experience", "Briefly describe your managerial experience."),
    ("strengths", "What are your main strengths?"),
    ("biggest_achievement", "Which achievement are you proudest of?"),
    ("setback", "Tell me about a time something went wrong, and what you did."),
    ("questions_for_us", "What questions do you have for us?"),
)
#: The reusable list starts as the interview questions.
STANDARD_QUESTIONS = INTERVIEW_QUESTIONS

#: What depends on the posting and its country, asked on each application.
JOB_QUESTIONS: tuple[tuple[str, str], ...] = (
    ("salary_expectation", "What are your salary expectations for this role?"),
    (
        "work_authorization",
        "Do you have the right to work in the country of this job, or do you need "
        "visa sponsorship?",
    ),
    ("why_role", "Why do you want this role, at this company?"),
    ("why_fit", "Why are you a good fit for this role?"),
)
#: Asked only when the job is in another country than the one the user lives in.
MOVE_QUESTION: tuple[str, str] = (
    "why_country",
    "Why do you want to move to the country of this job?",
)
JOB_KEYS: frozenset[str] = frozenset(key for key, _ in (*JOB_QUESTIONS, MOVE_QUESTION))
#: Keys an earlier version kept in the reusable list and that have moved.
_MOVED_FROM_REUSABLE: frozenset[str] = ABOUT_YOU_KEYS | {
    "salary_expectation",
    "work_authorization",
}
_INTERVIEW_ORDER: dict[str, int] = {
    key: index for index, (key, _) in enumerate(INTERVIEW_QUESTIONS)
}


class TooManyAnswersError(ValueError):
    """Saving would put more than MAX_ANSWERS_PER_SCOPE answers in one scope."""


def moves_country(job: dict[str, Any] | None, home: str | None) -> bool:
    """True when ``job`` is in another country than the place the user lives in.

    Only when both are known: a job with no country, or a master CV that does not
    say where the user lives, asks nobody why they want to move.
    """
    country = job_country(job) if job else None
    if not country or not (home or "").strip():
        return False
    there, here = find_country(country), find_country(home)
    if there and here:
        return there.code != here.code
    if there or here:
        return True
    # Neither country is on file: the user's place names the job's, or it does not.
    return " ".join(country.casefold().split()) not in " ".join(
        (home or "").casefold().split()
    )


async def job_questions(db: Database, resume_id: str) -> list[tuple[str, str]]:
    """The standard questions of the application ``resume_id`` was written for.

    None for a resume that has no job (the master CV).
    """
    improvement = await db.get_improvement_by_tailored_resume(resume_id)
    job = await db.get_job(improvement["job_id"]) if improvement else None
    if job is None:
        return []
    master = await db.get_master_resume()
    personal = ((master or {}).get("processed_data") or {}).get("personalInfo") or {}
    questions = list(JOB_QUESTIONS)
    if moves_country(job, personal.get("location")):
        # Beside the other question about the country.
        questions.insert(2, MOVE_QUESTION)
    return questions


def _empty(questions: list[tuple[str, str]]) -> list[dict[str, Any]]:
    """Questions as rows that wait for their answer."""
    return [
        {"key": key, "question": question, "answer": "", "status": "needs_input"}
        for key, question in questions
    ]


def resolved_status(item: AnswerItem) -> str:
    """The item's status, or the one its text implies when none is given."""
    if not item.answer.strip():
        return "needs_input"
    return item.status or "ready"


def to_rows(items: list[AnswerItem]) -> list[dict[str, Any]]:
    """Items as the rows the database stores."""
    return [
        {
            "key": item.key,
            "question": item.question,
            "answer": item.answer.strip(),
            "status": resolved_status(item),
        }
        for item in items
    ]


def _interview_first(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Standard interview questions in asking order, then the user's own."""
    return sorted(
        rows,
        key=lambda row: (
            _INTERVIEW_ORDER.get(row.get("key") or "", len(_INTERVIEW_ORDER)),
            row["position"],
        ),
    )


async def _move_out_of_reusable(db: Database, stored: list[dict[str, Any]]) -> None:
    """Bring a reusable list from the earlier layout to the current one. Runs once.

    A fact about the user goes to the master CV with its answer. Salary and right
    to work are asked per job now: an empty one is dropped, an answered one is
    kept as the user's own question. The interview questions the list lacks are
    added.
    """
    facts = {
        question["key"]: question for question in await master_cv.ensure_about_you(db)
    }
    for row in stored:
        key = row.get("key")
        if key not in _MOVED_FROM_REUSABLE:
            continue
        answer = (row.get("answer") or "").strip()
        if key in ABOUT_YOU_KEYS:
            fact = facts.get(key)
            if answer and fact and not (fact.get("answer") or "").strip():
                await db.update_profile_question(
                    fact["question_id"],
                    {"answer": answer, "status": "answered", "source": "user"},
                )
            await db.delete_answer(row["answer_id"])
        elif answer:
            await db.update_answer(row["answer_id"], {"key": None})
        else:
            await db.delete_answer(row["answer_id"])
    held = {row.get("key") for row in await db.list_answers(None)}
    missing = [
        (key, question) for key, question in INTERVIEW_QUESTIONS if key not in held
    ]
    if missing:
        await db.save_answers(None, _empty(missing))
    await master_cv.sync_answers(db)


async def list_reusable_answers(db: Database) -> list[dict[str, Any]]:
    """The reusable answers, with the interview questions added the first time."""
    stored = await db.list_answers(None)
    if not stored:
        stored = await db.save_answers(
            None, _empty(list(INTERVIEW_QUESTIONS)), only_if_empty=True
        )
    elif any(row.get("key") in _MOVED_FROM_REUSABLE for row in stored):
        await _move_out_of_reusable(db, stored)
        stored = await db.list_answers(None)
    return _interview_first(stored)


async def list_application_answers(
    db: Database, resume_id: str, *, start_with_job_questions: bool = True
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """One application's answers, and the master CV facts a recruiter also asks for.

    A new application starts with the questions that depend on the job
    (``job_questions``). A row that
    asks for a fact about the user and holds no text of its own shows the master
    CV's answer (``from_master``), so the fact is typed once and read everywhere.
    The second list holds the facts no row of the application asks for.
    ``start_with_job_questions`` is False for a resume that is not an application
    (the master), which has no job to ask about.
    """
    rows = await db.list_answers(resume_id)
    if not rows and start_with_job_questions:
        rows = await db.save_answers(
            resume_id,
            _empty(await job_questions(db, resume_id) or list(JOB_QUESTIONS)),
            only_if_empty=True,
        )
    facts = await master_cv.about_you_facts(db)
    by_key = {fact["key"]: fact for fact in facts}
    shown: list[dict[str, Any]] = []
    for row in rows:
        fact = by_key.get(row.get("key") or "")
        if fact and fact["answer"] and not (row.get("answer") or "").strip():
            row = {
                **row,
                "answer": fact["answer"],
                "status": "ready",
                "from_master": True,
            }
        shown.append(row)
    asked = {row.get("key") for row in rows}
    return shown, [fact for fact in facts if fact["key"] not in asked]


async def save_answers(
    db: Database, resume_id: str | None, items: list[AnswerItem], *, replace: bool
) -> list[dict[str, Any]]:
    """Add or update answers in one scope, within the per-scope limit.

    In the reusable list a fact about the user (notice period, languages) is not
    stored here: it is written to the master CV, where applications read it. A
    question that depends on the job (salary, right to work) is kept there only
    as the user's own question, without its key.
    """
    if resume_id is None:
        # The interview questions exist before the first save, so a key such as
        # reason_for_leaving updates its row and never adds a second one.
        await list_reusable_answers(db)
        items = await _route_reusable(db, items)
    if not replace:
        stored = await db.list_answers(resume_id)
        if len(stored) + len(items) > MAX_ANSWERS_PER_SCOPE:
            keys = {row["key"] for row in stored if row["key"]}
            questions = {" ".join(row["question"].casefold().split()) for row in stored}
            added = [
                item
                for item in items
                if item.key not in keys
                and " ".join(item.question.casefold().split()) not in questions
            ]
            if len(stored) + len(added) > MAX_ANSWERS_PER_SCOPE:
                raise TooManyAnswersError(
                    f"At most {MAX_ANSWERS_PER_SCOPE} answers fit in one list."
                )
    return await db.save_answers(resume_id, to_rows(items), replace=replace)


async def _route_reusable(db: Database, items: list[AnswerItem]) -> list[AnswerItem]:
    """Send facts about the user to the master CV; return what stays in the list."""
    kept: list[AnswerItem] = []
    facts = [item for item in items if item.key in ABOUT_YOU_KEYS]
    if facts:
        by_key = {q["key"]: q for q in await master_cv.ensure_about_you(db)}
        for item in facts:
            fact = by_key.get(item.key)
            answer = item.answer.strip()
            if fact is None or not answer:
                continue
            await db.update_profile_question(
                fact["question_id"],
                {"answer": answer, "status": "answered", "source": "standard"},
            )
        await master_cv.sync_answers(db)
    for item in items:
        if item.key in ABOUT_YOU_KEYS:
            continue
        kept.append(
            item.model_copy(update={"key": None}) if item.key in JOB_KEYS else item
        )
    return kept


def counts(by_status: dict[str, int] | None) -> AnswerCounts:
    """Status counts as the overview reports them."""
    by_status = by_status or {}
    return AnswerCounts(
        total=sum(by_status.values()),
        ready=by_status.get("ready", 0),
        draft=by_status.get("draft", 0),
        needs_input=by_status.get("needs_input", 0),
    )
