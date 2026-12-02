"""Pydantic schemas for answers to recruiter questions and the home overview."""

from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.schemas.agent import AgentRun
from app.schemas.applications import ApplicationStatus
from app.schemas.counts import AnswerCounts
from app.services.country_guide import CountryGuide

#: ``ready``: the user can paste it. ``draft``: written for the user to check.
#: ``needs_input``: only the user knows the answer.
AnswerStatus = Literal["ready", "draft", "needs_input"]

MAX_QUESTION_LENGTH = 500
MAX_ANSWER_LENGTH = 5000
MAX_ANSWERS_PER_SCOPE = 100


class AnswerItem(BaseModel):
    """One question with its answer, as the agent or the app writes it."""

    key: str | None = Field(default=None, max_length=64, pattern=r"^[a-z0-9_]+$")
    question: str = Field(min_length=1, max_length=MAX_QUESTION_LENGTH)
    answer: str = Field(default="", max_length=MAX_ANSWER_LENGTH)
    # Omitted: ready when there is an answer, needs_input when there is none.
    status: AnswerStatus | None = None

    @field_validator("question")
    @classmethod
    def _question_has_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("question must not be blank")
        return value.strip()


class AnswerCreate(AnswerItem):
    """Add one question, to an application or to the reusable set."""

    resume_id: str | None = None


class AnswersSave(BaseModel):
    """Add or update several answers in one scope."""

    resume_id: str | None = None
    items: list[AnswerItem] = Field(max_length=MAX_ANSWERS_PER_SCOPE)
    # True removes the stored answers that are not in ``items``.
    replace: bool = False


class AnswerUpdate(BaseModel):
    """Edit one stored answer. Only the given fields change."""

    question: str | None = Field(
        default=None, min_length=1, max_length=MAX_QUESTION_LENGTH
    )
    answer: str | None = Field(default=None, max_length=MAX_ANSWER_LENGTH)
    status: AnswerStatus | None = None

    @field_validator("question")
    @classmethod
    def _question_has_text(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("question must not be blank")
        return value.strip() if value is not None else None


class AnswerResponse(BaseModel):
    """A stored answer."""

    answer_id: str
    resume_id: str | None = None
    key: str | None = None
    question: str
    answer: str
    status: AnswerStatus
    position: int
    updated_at: str
    #: True when the text shown is the master CV's answer: this question is a fact
    #: about the user, and nothing was written for it on this application.
    from_master: bool = False


class AboutYouFact(BaseModel):
    """A fact about the user that holds for every job, kept in the master CV."""

    key: str
    question: str
    answer: str = ""


class AnswerListResponse(BaseModel):
    """The answers of one application, or the reusable set when resume_id is null."""

    resume_id: str | None = None
    items: list[AnswerResponse]
    #: For an application: the master CV's facts a recruiter also asks for (notice
    #: period, current pay, relocation, work mode, languages), except those the
    #: application's own list already holds.
    about_you: list[AboutYouFact] = Field(default_factory=list)
    #: The last time the empty answers of this list were handed to the user's
    #: agent to write, if ever.
    agent_run: AgentRun | None = None


class OverviewApplication(BaseModel):
    """One application on the home page: its job, its resume and its answers."""

    #: The tailored resume; None while the job is saved and no resume is written.
    resume_id: str | None = None
    title: str | None = None
    processing_status: str | None = None
    created_at: str | None = None
    updated_at: str | None = None
    job_id: str | None = None
    company: str | None = None
    role: str | None = None
    country: str | None = None
    # ISO 3166-1 alpha-2, when the country is one on file.
    country_code: str | None = None
    location: str | None = None
    #: ISO 639-1 code of the posting's language, when it is not English.
    language: str | None = None
    application_id: str | None = None
    status: ApplicationStatus | None = None
    score: float | None = None
    answers: AnswerCounts


class OverviewResponse(BaseModel):
    """Everything the home page shows below the master resume."""

    max_master_resumes: int
    faq: AnswerCounts
    applications: list[OverviewApplication]


class CountryListResponse(BaseModel):
    """Every country with resume conventions on file."""

    countries: list[CountryGuide]
