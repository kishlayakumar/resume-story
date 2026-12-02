"""The master CV against one job: what it covers and what it lacks."""

from typing import Literal

from pydantic import BaseModel, Field

Band = Literal["strong", "good", "stretch"]
#: What the agent found for one requirement: the CV shows it, shows part of it, or not.
Verdict = Literal["shown", "partly", "missing"]


class FitTerm(BaseModel):
    """One thing the posting asks for."""

    keyword: str
    #: "required", "preferred" or "other" (a keyword outside both lists).
    kind: str
    #: Judged fit only: the words of the master CV that show it.
    evidence: str | None = None
    #: Judged fit only: one sentence on why it counts, or on what is missing.
    note: str | None = None


class FitJudgement(BaseModel):
    """An agent's verdict on one requirement of a posting, as it hands it in."""

    #: The requirement in a few of the posting's own words.
    requirement: str
    #: "required": the posting says the person must have it. "preferred": nice to
    #: have. "other": what the person will do in the role, and anything unmarked.
    kind: Literal["required", "preferred", "other"] = "other"
    verdict: Verdict
    #: Words copied from the master CV. Needed for "shown" and "partly".
    evidence: str | None = None
    note: str | None = None


class FitReport(BaseModel):
    """The master CV against one job."""

    #: False when the job has no extracted requirements yet.
    available: bool = False
    #: True when an agent judged each requirement against the master CV; false
    #: when this is the plain word match.
    judged: bool = False
    judged_at: str | None = None
    match_percentage: float | None = None
    #: The same share over the required skills alone; None when the job lists none.
    required_percentage: float | None = None
    band: Band | None = None
    #: 0-100, how close the CV's titles are to the job's title; None when unknown.
    title_match: float | None = None
    strong: list[FitTerm] = Field(default_factory=list)
    #: Judged fit only: requirements the CV shows in part. They count half.
    partly: list[FitTerm] = Field(default_factory=list)
    gaps: list[FitTerm] = Field(default_factory=list)
    total: int = 0
