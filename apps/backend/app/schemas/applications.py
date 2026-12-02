"""Pydantic schemas for the Kanban application tracker."""

from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator
from pydantic.json_schema import SkipJsonSchema

from app.schemas.agent import AgentRun
from app.schemas.counts import AnswerCounts
from app.schemas.fit import FitReport
from app.schemas.models import InterviewPrepData

#: Where a rejection happened: on the resume alone, after a recruiter's first
#: contact, after an interview, or at the offer.
RejectionStage = Literal["resume", "screen", "interview", "offer"]

MAX_EVENT_CHARACTERS = 20_000
MAX_REASON_CHARACTERS = 5_000


class ApplicationStatus(str, Enum):
    """The seven stable tracker columns (decoupled from i18n labels)."""

    saved = "saved"
    applied = "applied"
    no_response = "no_response"
    response = "response"
    interview = "interview"
    accepted = "accepted"
    rejected = "rejected"


# Order the board renders columns in.
APPLICATION_STATUS_ORDER: list[str] = [s.value for s in ApplicationStatus]


class ApplicationResponse(BaseModel):
    """A single tracker card."""

    application_id: str
    job_id: str
    resume_id: str
    master_resume_id: str | None = None
    status: ApplicationStatus
    company: str | None = None
    role: str | None = None
    applied_at: str | None = None
    notes: str | None = None
    rejection_stage: RejectionStage | None = None
    rejection_reason: str | None = None
    lessons: str | None = None
    position: int
    created_at: str
    updated_at: str


class ApplicationEventResponse(BaseModel):
    """One entry in a card's timeline."""

    event_id: str
    application_id: str
    kind: Literal["note", "reply", "status"]
    body: str = ""
    from_status: str | None = None
    to_status: str | None = None
    signal: str | None = None
    evidence: str | None = None
    created_at: str


class ApplicationEventCreate(BaseModel):
    """A note, or a reply from the employer pasted as it arrived.

    ``kind`` "auto" reads the text: a message that looks like a rejection, an
    invitation, an offer or a recruiter's question is stored as a reply and
    moves the card; anything else is stored as a note.
    """

    body: str = Field(min_length=1, max_length=MAX_EVENT_CHARACTERS)
    kind: Literal["auto", "note", "reply"] = "auto"

    @field_validator("body")
    @classmethod
    def _body_has_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("body must not be blank")
        return value.strip()


class ApplicationEventResult(BaseModel):
    """What adding a timeline entry did to the card."""

    event: ApplicationEventResponse
    application: ApplicationResponse
    #: True when the card moved to another column because of this entry.
    moved: bool = False
    #: The column the card was in before, so the move can be undone.
    previous_status: ApplicationStatus | None = None
    signal: str | None = None
    #: A column the reply points to but was not sure enough to move to.
    suggested_status: ApplicationStatus | None = None
    evidence: str | None = None


class ApplicationJob(BaseModel):
    """The posting behind a card."""

    job_id: str
    content: str = ""
    country: str | None = None
    country_code: str | None = None
    location: str | None = None
    source_url: str | None = None
    #: ISO 639-1 code of the posting's language, when it could be told.
    language: str | None = None
    language_name: str | None = None
    #: The posting in English, when it was written in another language.
    translation: str | None = None
    #: True once the requirements were extracted, which is what fit is scored on.
    has_keywords: bool = False


class ApplicationDetailResponse(ApplicationResponse):
    """A card with everything its page shows.

    ``resume`` is null when the referenced resume has been deleted — the modal
    renders "resume unavailable" rather than 500ing.
    """

    job_content: str | None = None
    resume: dict[str, Any] | None = None
    job: ApplicationJob | None = None
    #: False while the job is only saved and no resume was written for it.
    has_resume: bool = False
    resume_title: str | None = None
    cover_letter: str | None = None
    interview_prep: InterviewPrepData | None = None
    score: float | None = None
    answers: AnswerCounts = Field(default_factory=AnswerCounts)
    events: list[ApplicationEventResponse] = Field(default_factory=list)
    #: The master CV against this job.
    fit: FitReport = Field(default_factory=FitReport)
    #: The last time this application was handed to the user's agent, if ever.
    agent_run: AgentRun | None = None
    #: The last time its rejection was handed to the agent to review, if ever.
    rejection_run: AgentRun | None = None


class ApplicationListResponse(BaseModel):
    """Applications grouped by column. All seven keys are always present."""

    columns: dict[str, list[ApplicationResponse]]


class ManualApplicationCreate(BaseModel):
    """Create a card from a pasted JD (no prior tailoring).

    The router creates the job from ``job_description`` then the application.
    ``company``/``role`` are optional overrides; when omitted the router runs a
    best-effort extraction.
    """

    #: The resume the card holds; the default master CV when omitted.
    resume_id: str | None = None
    job_description: str = Field(min_length=1)
    company: str | None = None
    role: str | None = None
    status: ApplicationStatus = ApplicationStatus.applied
    notes: str | None = None
    #: The country the user is applying in ("Germany", "DE").
    country: str | None = Field(default=None, max_length=80)
    location: str | None = Field(default=None, max_length=120)
    #: The posting's web address, when the job was read from a link.
    source_url: str | None = Field(default=None, max_length=2000)


class ApplicationUpdate(BaseModel):
    """Partial update — every field optional."""

    status: ApplicationStatus | SkipJsonSchema[None] = None
    position: int | None = None
    notes: str | None = None
    company: str | None = None
    role: str | None = None
    applied_at: str | None = None
    rejection_stage: RejectionStage | None = None
    rejection_reason: str | None = Field(default=None, max_length=MAX_REASON_CHARACTERS)
    lessons: str | None = Field(default=None, max_length=MAX_REASON_CHARACTERS)

    @field_validator("status")
    @classmethod
    def reject_null_status(cls, value: ApplicationStatus | None) -> ApplicationStatus:
        """Omission preserves status; an explicitly supplied null is invalid."""
        if value is None:
            raise ValueError("Status cannot be null")
        return value


class BulkStatusUpdate(BaseModel):
    """Move many cards to one column."""

    application_ids: list[str] = Field(min_length=1)
    status: ApplicationStatus


class BulkDelete(BaseModel):
    """Delete many cards."""

    application_ids: list[str] = Field(min_length=1)


class ApplicationActionResponse(BaseModel):
    """Generic acknowledgement for bulk/destructive actions."""

    message: str
    affected: int


class JobFetchRequest(BaseModel):
    """A link to a job posting to read."""

    url: str = Field(min_length=4, max_length=2000)


class JobTranslation(BaseModel):
    """A posting's English version, written by the agent or the configured model."""

    translation: str = Field(min_length=1, max_length=200_000)
    language: str | None = Field(default=None, max_length=12)


class GapCount(BaseModel):
    """A requirement the master CV does not show, and how many jobs ask for it."""

    keyword: str
    count: int


class WaitingApplication(BaseModel):
    """A sent application with no reply yet."""

    application_id: str
    company: str | None = None
    role: str | None = None
    days: int


class LessonNote(BaseModel):
    """What one rejected application taught."""

    application_id: str
    company: str | None = None
    role: str | None = None
    rejection_stage: RejectionStage | None = None
    lessons: str


class InsightsResponse(BaseModel):
    """What the applications so far say about the search."""

    total: int = 0
    by_status: dict[str, int] = Field(default_factory=dict)
    #: Applications that were sent (every column after Saved).
    sent: int = 0
    #: Sent applications a person answered.
    replies: int = 0
    reply_rate: float | None = None
    interviews: int = 0
    offers: int = 0
    rejections: int = 0
    rejections_by_stage: dict[str, int] = Field(default_factory=dict)
    #: The stage most rejections happen at, once there are at least two.
    focus: RejectionStage | None = None
    waiting: list[WaitingApplication] = Field(default_factory=list)
    top_gaps: list[GapCount] = Field(default_factory=list)
    lessons: list[LessonNote] = Field(default_factory=list)
