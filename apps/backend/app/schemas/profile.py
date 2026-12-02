"""Schemas for the career file: the sources and answers the master CV is built from."""

from typing import Literal

from pydantic import BaseModel, Field, field_validator

DocumentKind = Literal["resume", "cover_letter", "job_description", "notes"]
QuestionStatus = Literal["open", "answered", "merged", "skipped"]
QuestionSource = Literal["agent", "gap", "user", "standard", "document"]

MAX_DOCUMENTS = 40
MAX_DOCUMENT_CHARACTERS = 120_000
MAX_UPLOADS_PER_REQUEST = 10
MAX_QUESTIONS = 200
MAX_PURPOSE_CHARACTERS = 300
#: How many questions an agent may have waiting for the user at once. A question
#: is a cost to the user: a short list gets answered, a long one gets abandoned.
MAX_WAITING_QUESTIONS = 5
MAX_QUESTION_CHARACTERS = 600
MAX_ANSWER_CHARACTERS = 8_000
MAX_TOPIC_CHARACTERS = 80


class ProfileDocumentResponse(BaseModel):
    """A source document, without its text."""

    document_id: str
    kind: DocumentKind
    title: str
    filename: str | None = None
    characters: int
    excerpt: str = ""
    created_at: str


class ProfileDocumentDetail(ProfileDocumentResponse):
    """A source document with its text as Markdown."""

    content: str


class ProfileDocumentText(BaseModel):
    """A source pasted as text: notes, a story, a posting."""

    kind: DocumentKind = "notes"
    title: str = Field(default="", max_length=120)
    content: str = Field(min_length=1, max_length=MAX_DOCUMENT_CHARACTERS)

    @field_validator("content")
    @classmethod
    def _content_has_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("content must not be blank")
        return value.strip()


class UploadFailure(BaseModel):
    """A file that could not be added, and why."""

    filename: str
    reason: str


class ProfileUploadResult(BaseModel):
    """What an upload of several files added."""

    added: list[ProfileDocumentResponse] = Field(default_factory=list)
    failed: list[UploadFailure] = Field(default_factory=list)


class ProfileQuestionResponse(BaseModel):
    """A question about the user's career and their answer."""

    question_id: str
    #: Stable name of a standard fact about the user ("notice_period"); None otherwise.
    key: str | None = None
    topic: str = ""
    question: str
    #: The resume line the answer completes, with a blank for the missing fact.
    purpose: str = ""
    answer: str = ""
    status: QuestionStatus
    source: QuestionSource = "agent"
    job_id: str | None = None
    position: int = 0
    updated_at: str


class ProfileQuestionItem(BaseModel):
    """A question to add, or one to update by id or by its wording."""

    question_id: str | None = None
    #: A standard fact about the user: current_compensation, notice_period, relocation,
    #: work_mode or languages.
    key: str | None = Field(default=None, max_length=40)
    topic: str | None = Field(default=None, max_length=MAX_TOPIC_CHARACTERS)
    question: str | None = Field(default=None, max_length=MAX_QUESTION_CHARACTERS)
    #: What the answer is for: the resume line it completes, with "__" where the
    #: missing fact goes. Required when you ask the user something new.
    purpose: str | None = Field(default=None, max_length=MAX_PURPOSE_CHARACTERS)
    answer: str | None = Field(default=None, max_length=MAX_ANSWER_CHARACTERS)
    status: QuestionStatus | None = None
    source: QuestionSource | None = None
    job_id: str | None = None


class ProfileQuestionCreate(BaseModel):
    """A question the user adds, usually with its answer: experience they want on file."""

    topic: str = Field(default="", max_length=MAX_TOPIC_CHARACTERS)
    question: str = Field(min_length=1, max_length=MAX_QUESTION_CHARACTERS)
    answer: str = Field(default="", max_length=MAX_ANSWER_CHARACTERS)
    source: QuestionSource = "user"
    job_id: str | None = None

    @field_validator("question")
    @classmethod
    def _question_has_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("question must not be blank")
        return value.strip()


class ProfileQuestionUpdate(BaseModel):
    """Partial update of one question."""

    topic: str | None = Field(default=None, max_length=MAX_TOPIC_CHARACTERS)
    question: str | None = Field(default=None, max_length=MAX_QUESTION_CHARACTERS)
    answer: str | None = Field(default=None, max_length=MAX_ANSWER_CHARACTERS)
    status: QuestionStatus | None = None


class ProfileCounts(BaseModel):
    """How full the career file is."""

    documents: int = 0
    questions: int = 0
    open: int = 0
    #: Answered and not yet written into the master CV.
    answered: int = 0
    merged: int = 0


class MasterCvSummary(BaseModel):
    """The master CV, without its text."""

    resume_id: str
    title: str
    filename: str | None = None
    characters: int = 0
    updated_at: str | None = None
    #: False for a master CV built in the app that has no document yet.
    has_document: bool = False
    #: True once the document was read into the structured copy resumes are cut from.
    has_base: bool = False


class MasterCvDetail(MasterCvSummary):
    """The master CV with its document as Markdown."""

    content: str = ""


class MasterCvUploadResult(BaseModel):
    """What uploading a master CV did."""

    master: MasterCvSummary
    #: True when an earlier document was replaced (it is kept as a source document).
    replaced: bool = False
    #: Questions the document lists as open that were added to the pending ones.
    questions_added: int = 0
    #: True when the document was put on the agent's queue (or is being read), with
    #: no prompt for the user to copy.
    review_started: bool = False


class ProfileResponse(BaseModel):
    """The master CV and what feeds it: source documents and questions."""

    master: MasterCvSummary | None = None
    documents: list[ProfileDocumentResponse] = Field(default_factory=list)
    questions: list[ProfileQuestionResponse] = Field(default_factory=list)
    counts: ProfileCounts = Field(default_factory=ProfileCounts)
