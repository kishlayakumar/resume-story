"""Which layout a resume for a job should use, and how long it may be. No LLM.

The builder used to show ten layouts side by side and leave the choice to the
user. A person applying for a job does not want to weigh ten thumbnails: they
want to know which one to send. So the app says which layout fits best for the
job's country, offers the few that are up to standard, and holds every one of
them to the same length.

Every country on file gets the one-column layout: it is the one software that
screens resumes reads in order, top to bottom, and it is accepted everywhere.
The choice is stored per country (``CountryGuide.layout``), so a country whose
own convention calls for something else can say so in one place.
"""

from typing import Any

from pydantic import BaseModel, Field

from app.services.country_guide import find_country

#: A resume written for a job is at most this long, whatever a country accepts.
RESUME_MAX_PAGES = 2
#: The layouts the builder offers, best fit first. The others still render, so a
#: resume saved on one keeps its look until the user moves it.
OFFERED_LAYOUTS: tuple[str, ...] = (
    "swiss-single",
    "modern",
    "swiss-two-column",
    "latex",
)
#: The layout for a job whose country is not on file.
DEFAULT_LAYOUT = OFFERED_LAYOUTS[0]


class LayoutAdvice(BaseModel):
    """What the builder shows above its layouts for one resume."""

    template: str = Field(description="The layout that fits best.")
    offered: list[str] = Field(description="The layouts on offer, best fit first.")
    tailored: bool = Field(description="Written for a job, so the page limit applies.")
    max_pages: int | None = Field(description="The page limit; None for a master CV.")
    country: str | None = None
    country_code: str | None = None
    page_size: str | None = None
    #: leave_out, optional or expected: what a recruiter there makes of a photo.
    photo: str | None = None


class ResumePages(BaseModel):
    """How long a resume is with one formatting, measured on its real PDF."""

    page_count: int
    #: How far down each page the text reaches, 0 to 1; None for a page with no text.
    page_fills: list[float | None]


def job_country(job: dict[str, Any]) -> str | None:
    """The country the job is in: the stored one, else one its location names."""
    country = job.get("country")
    if isinstance(country, str) and country.strip():
        return country.strip()
    found = find_country(job.get("location"))
    return found.name if found else None


def max_pages_for(job: dict[str, Any] | None) -> int | None:
    """The longest a resume written for ``job`` may be; None without a job.

    Two pages, or the country's own limit where that is shorter. A recruiter
    reads the first page and skims the second: a few countries accept a third,
    and a resume cut to what this job needs does not use it.
    """
    if not job:
        return None
    guide = find_country(job_country(job))
    return min(guide.max_pages, RESUME_MAX_PAGES) if guide else RESUME_MAX_PAGES


def recommended_layout(job: dict[str, Any] | None) -> str:
    """The layout to use for ``job``: its country's, else the default."""
    guide = find_country(job_country(job)) if job else None
    return guide.layout if guide else DEFAULT_LAYOUT


def layout_advice(job: dict[str, Any] | None) -> LayoutAdvice:
    """The layout that fits best for a resume written for ``job`` (None: a master CV)."""
    guide = find_country(job_country(job)) if job else None
    best = recommended_layout(job)
    return LayoutAdvice(
        template=best,
        offered=[best, *(name for name in OFFERED_LAYOUTS if name != best)],
        tailored=job is not None,
        max_pages=max_pages_for(job),
        country=guide.name if guide else (job_country(job) if job else None),
        country_code=(guide.code or None) if guide else None,
        page_size=guide.page_size if guide else None,
        photo=guide.photo if guide else None,
    )
