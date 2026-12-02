"""SQLAlchemy ORM models for Resume Story.

A single declarative ``Base`` backs all tables (doc tables migrated from
TinyDB plus the ``applications``, ``api_keys``, timeline and career-file tables). The facade in
``app/database.py`` converts ORM rows to plain dicts so the rest of the app
never sees ORM objects — preserving the TinyDB-era contracts.
"""

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    Float,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def _utcnow_iso() -> str:
    """Return the current UTC time as an ISO-8601 string.

    Timestamps are stored as strings (not native datetimes) to preserve the
    TinyDB-era behavior: code compares them lexically and returns them to
    clients verbatim.
    """
    return datetime.now(timezone.utc).isoformat()


class Base(DeclarativeBase):
    """Declarative base shared by every table."""


class Resume(Base):
    """A resume document (master or tailored)."""

    __tablename__ = "resumes"

    resume_id: Mapped[str] = mapped_column(String, primary_key=True)
    content: Mapped[str] = mapped_column(Text)
    content_type: Mapped[str] = mapped_column(String, default="md")
    filename: Mapped[str | None] = mapped_column(String, nullable=True)
    is_master: Mapped[bool] = mapped_column(Boolean, default=False)
    # Exactly one master is the default tailoring source (enforced by the partial
    # unique index below plus Database invariants: default implies is_master).
    is_default_master: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )
    parent_id: Mapped[str | None] = mapped_column(String, nullable=True)
    processed_data: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    processing_status: Mapped[str] = mapped_column(String, default="pending")
    processing_token: Mapped[str | None] = mapped_column(String, nullable=True)
    cover_letter: Mapped[str | None] = mapped_column(Text, nullable=True)
    outreach_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    interview_prep: Mapped[str | None] = mapped_column(Text, nullable=True)
    title: Mapped[str | None] = mapped_column(String, nullable=True)
    # original_markdown has *absence* semantics in the TinyDB era: the key was
    # omitted entirely when None. The facade reproduces that by only emitting
    # the key when this column is non-null.
    original_markdown: Mapped[str | None] = mapped_column(Text, nullable=True)
    # The resume's formatting (template, margins, fonts...); None until the user
    # formats it in the builder, which means the default template.
    template_settings: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[str] = mapped_column(String, default=_utcnow_iso)
    updated_at: Mapped[str] = mapped_column(String, default=_utcnow_iso)

    __table_args__ = (
        # Many masters (career tracks) may exist; at most one is the default.
        Index(
            "ux_resumes_single_default_master",
            "is_default_master",
            unique=True,
            sqlite_where=text("is_default_master = 1"),
            postgresql_where=text("is_default_master"),
        ),
    )


class Job(Base):
    """A job description.

    Only the stable columns are first-class; everything the pipeline attaches
    dynamically (``job_keywords``, ``job_keywords_hash``, ``preview_hash``,
    ``preview_hashes``, ``preview_prompt_id``, ``company``, ``role``) lives in
    ``metadata_json``. The facade flattens that map to top-level keys on read
    and merges non-core keys into it on update, reproducing TinyDB semantics.
    """

    __tablename__ = "jobs"

    job_id: Mapped[str] = mapped_column(String, primary_key=True)
    content: Mapped[str] = mapped_column(Text)
    resume_id: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[str] = mapped_column(String, default=_utcnow_iso)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


class Improvement(Base):
    """A tailoring result linking an original resume, a tailored resume, and a job."""

    __tablename__ = "improvements"

    request_id: Mapped[str] = mapped_column(String, primary_key=True)
    original_resume_id: Mapped[str] = mapped_column(String)
    tailored_resume_id: Mapped[str] = mapped_column(String, index=True)
    job_id: Mapped[str] = mapped_column(String)
    improvements: Mapped[list] = mapped_column(JSON, default=list)
    # Last calculated ATS score against this job: {"score": {...}, "calculated_at": iso}.
    ats_score: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    # Keywords the user forced into this resume (they lead interview prep).
    forced_keywords: Mapped[list | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[str] = mapped_column(String, default=_utcnow_iso)


class TailoringPreview(Base):
    """An accepted preview, bounded confirmation claim and immutable result."""

    __tablename__ = "tailoring_previews"
    __table_args__ = (
        Index(
            "ix_preview_compatibility",
            "source_id",
            "job_id",
            "payload_hash",
            "created_at",
        ),
    )

    improvements: Mapped[list[dict[str, Any]] | None] = mapped_column(
        JSON, nullable=True
    )
    # Condensed source used by harness bullet selection; NULL = full source.
    source_data: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)

    preview_id: Mapped[str] = mapped_column(String, primary_key=True)
    source_id: Mapped[str] = mapped_column(String, index=True)
    job_id: Mapped[str] = mapped_column(String, index=True)
    payload_hash: Mapped[str] = mapped_column(String)
    source_hash: Mapped[str] = mapped_column(String)
    job_hash: Mapped[str] = mapped_column(String)
    created_at: Mapped[str] = mapped_column(String)
    expires_at: Mapped[str] = mapped_column(String, index=True)
    result_resume_id: Mapped[str | None] = mapped_column(
        String, nullable=True, index=True
    )
    claim_token: Mapped[str | None] = mapped_column(String, nullable=True)
    claim_expires_at: Mapped[str | None] = mapped_column(String, nullable=True)
    response_data: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)


class Application(Base):
    """A Kanban application-tracker card."""

    __tablename__ = "applications"
    __table_args__ = (
        # Concurrency-safe dedupe: a card is unique per (job, applied resume).
        # The app-level select-then-insert relies on this to collapse races.
        UniqueConstraint("job_id", "resume_id", name="uq_application_job_resume"),
    )

    application_id: Mapped[str] = mapped_column(String, primary_key=True)
    job_id: Mapped[str] = mapped_column(String, index=True)
    # The applied/tailored resume shown in the modal and opened by "Edit".
    resume_id: Mapped[str] = mapped_column(String, index=True)
    # Optional base resume the tailored one descends from (powers "stack" grouping).
    master_resume_id: Mapped[str | None] = mapped_column(String, nullable=True)
    status: Mapped[str] = mapped_column(String, default="applied", index=True)
    company: Mapped[str | None] = mapped_column(String, nullable=True)
    role: Mapped[str | None] = mapped_column(String, nullable=True)
    applied_at: Mapped[str | None] = mapped_column(String, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    # How a rejected application ended: the stage it stopped at ("resume",
    # "screen", "interview", "offer"), what the employer said, and what to
    # change next time.
    rejection_stage: Mapped[str | None] = mapped_column(String, nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    lessons: Mapped[str | None] = mapped_column(Text, nullable=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[str] = mapped_column(String, default=_utcnow_iso)
    updated_at: Mapped[str] = mapped_column(String, default=_utcnow_iso)


class ApplicationEvent(Base):
    """One entry in a card's timeline: a note, a pasted reply or a move."""

    __tablename__ = "application_events"

    event_id: Mapped[str] = mapped_column(String, primary_key=True)
    application_id: Mapped[str] = mapped_column(String, index=True)
    # "note" (the user's own words), "reply" (a message from the employer) or
    # "status" (the card moved).
    kind: Mapped[str] = mapped_column(String, default="note")
    body: Mapped[str] = mapped_column(Text, default="")
    from_status: Mapped[str | None] = mapped_column(String, nullable=True)
    to_status: Mapped[str | None] = mapped_column(String, nullable=True)
    # What a reply was read as ("rejection", "offer", "interview", "response",
    # "received") and the phrase that decided it.
    signal: Mapped[str | None] = mapped_column(String, nullable=True)
    evidence: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[str] = mapped_column(String, default=_utcnow_iso)


class AgentTask(Base):
    """Work the app hands to the user's agent, kept until an agent has done it.

    The queue is on disk, so it outlives the app and the agent session: a task
    nobody was there to take is still waiting when the skill is loaded again.
    """

    __tablename__ = "agent_tasks"

    task_id: Mapped[str] = mapped_column(String, primary_key=True)
    # What to do: "review_master_cv", "ask_questions" or "prepare_application".
    kind: Mapped[str] = mapped_column(String, index=True)
    # What it is about, for a task about one thing: the application's id.
    subject_id: Mapped[str | None] = mapped_column(String, nullable=True)
    # "queued" (waiting for an agent), "running" (an agent has it), "done" or "failed".
    status: Mapped[str] = mapped_column(String, default="queued", index=True)
    # Who has it: "session" (an agent session the user has open, with the skill)
    # or "app" (an agent the app started itself). None while queued.
    worker: Mapped[str | None] = mapped_column(String, nullable=True)
    # What the agent said it did, and why a failed task failed, for the user.
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    cost_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[str] = mapped_column(String, default=_utcnow_iso)
    started_at: Mapped[str | None] = mapped_column(String, nullable=True)
    finished_at: Mapped[str | None] = mapped_column(String, nullable=True)


class ProfileDocument(Base):
    """A source document in the career file: an old CV, a cover letter, a posting, notes."""

    __tablename__ = "profile_documents"

    document_id: Mapped[str] = mapped_column(String, primary_key=True)
    # "resume", "cover_letter", "job_description" or "notes".
    kind: Mapped[str] = mapped_column(String, default="resume")
    title: Mapped[str] = mapped_column(String, default="")
    filename: Mapped[str | None] = mapped_column(String, nullable=True)
    content: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[str] = mapped_column(String, default=_utcnow_iso)


class ProfileQuestion(Base):
    """A question asked to draw out detail for the master CV, and the user's answer."""

    __tablename__ = "profile_questions"

    question_id: Mapped[str] = mapped_column(String, primary_key=True)
    # Stable name of a standard fact about the user ("notice_period"), so the app
    # translates the question and an application can read the answer. None otherwise.
    key: Mapped[str | None] = mapped_column(String, nullable=True)
    # What the question is about ("Security", "Projects", an employer's name).
    topic: Mapped[str] = mapped_column(String, default="")
    question: Mapped[str] = mapped_column(Text)
    # What the answer is for: the resume line it completes, with a blank where the
    # missing fact goes ("Led a team of __ engineers as Head of Platform"). Shown
    # to the user under the question. None for questions asked before this existed,
    # and for those that need no reason (a standard fact, the user's own note).
    purpose: Mapped[str | None] = mapped_column(Text, nullable=True)
    answer: Mapped[str] = mapped_column(Text, default="")
    # "open" (waiting for the user), "answered" (not yet in the master CV),
    # "merged" (written into the master CV) or "skipped".
    status: Mapped[str] = mapped_column(String, default="open", index=True)
    # Who asked: "agent", "gap" (a missing requirement of a job), "user", "standard"
    # (a fact every recruiter asks for) or "document" (the answer was read from the
    # master CV document, which already says it).
    source: Mapped[str] = mapped_column(String, default="agent")
    job_id: Mapped[str | None] = mapped_column(String, nullable=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[str] = mapped_column(String, default=_utcnow_iso)
    updated_at: Mapped[str] = mapped_column(String, default=_utcnow_iso)


class Answer(Base):
    """An answer to a question recruiters ask.

    ``resume_id`` is None for the reusable answers that hold for every job (salary
    target, notice period, right to work) and the tailored resume's id for the
    answers written for one application.
    """

    __tablename__ = "answers"

    answer_id: Mapped[str] = mapped_column(String, primary_key=True)
    resume_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    # Stable name of a standard question ("salary_expectation"), so the agent and
    # the app address the same row. None for a question the user added.
    key: Mapped[str | None] = mapped_column(String, nullable=True)
    question: Mapped[str] = mapped_column(Text)
    answer: Mapped[str] = mapped_column(Text, default="")
    # "ready", "draft" (written for the user to check) or "needs_input".
    status: Mapped[str] = mapped_column(String, default="needs_input")
    position: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[str] = mapped_column(String, default=_utcnow_iso)
    updated_at: Mapped[str] = mapped_column(String, default=_utcnow_iso)


class ApiKey(Base):
    """An encrypted LLM provider API key.

    ``provider`` is the *key-store* provider name (e.g. ``google`` for the
    ``gemini`` LLM provider, via ``_PROVIDER_KEY_MAP``). Only ciphertext is
    stored; plaintext exists in memory only at call time.
    """

    __tablename__ = "api_keys"

    provider: Mapped[str] = mapped_column(String, primary_key=True)
    ciphertext: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[str] = mapped_column(String, default=_utcnow_iso)


class QueueItem(Base):
    """An individual job tailoring request in the sequential processing queue."""

    __tablename__ = "queue_items"

    item_id: Mapped[str] = mapped_column(String, primary_key=True)
    resume_id: Mapped[str] = mapped_column(String, index=True)
    job_description: Mapped[str] = mapped_column(Text)
    role: Mapped[str] = mapped_column(String, default="")
    company: Mapped[str] = mapped_column(String, default="")
    job_req_id: Mapped[str] = mapped_column(String, default="")
    status: Mapped[str] = mapped_column(String, default="pending", index=True)
    job_id: Mapped[str | None] = mapped_column(String, nullable=True)
    tailored_resume_id: Mapped[str | None] = mapped_column(String, nullable=True)
    title: Mapped[str | None] = mapped_column(String, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    rate_limit_seconds: Mapped[float] = mapped_column(Float, default=5.0)
    prompt_id: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[str] = mapped_column(String, default=_utcnow_iso)
    updated_at: Mapped[str] = mapped_column(String, default=_utcnow_iso)
