"""How well the master CV covers a job, before anything is tailored. No LLM.

The user reads this to decide whether to apply: what the posting asks for that
the CV already shows, what it asks for that the CV does not show, and the share
of each. A gap is where the user either adds experience they really have or
applies knowing it is missing.

There are two reports. The **word match** finds the posting's exact terms in the
CV; it is all an install without an agent has, and it reads low for a CV that
says the same thing in other words. The **judged fit** is an agent's verdict on
each requirement (``set_job_fit``): the agent decides, and this module checks
that every line it gives as proof really is in the master CV, then does the
arithmetic. A stored judgement replaces the word match.
"""

import re
import unicodedata
from datetime import datetime, timezone
from typing import Any

from pydantic import ValidationError

from app.schemas.fit import Band, FitJudgement, FitReport, FitTerm
from app.services.ats import compute_title_match
from app.services.refiner import _extract_all_text, job_keyword_terms
from app.services.text_match import keyword_in_text

#: Share of the posting's terms the CV must cover for each band.
STRONG_FROM = 75.0
GOOD_FROM = 50.0

#: The key a job's judged fit is stored under.
ASSESSMENT_KEY = "fit_assessment"
#: A posting's requirements, merged, fit in this many; more is a list of words.
MAX_REQUIREMENTS = 40
MAX_REQUIREMENT_CHARACTERS = 120
MAX_EVIDENCE_CHARACTERS = 300
MAX_NOTE_CHARACTERS = 300
#: From this many letters on, a line may also match with its spaces ignored
#: (text without spaces between words, and words a PDF split at a line end).
_SPACELESS_FROM = 16
#: A requirement the CV shows in part counts this much of one it shows.
PARTLY_WEIGHT = 0.5

_ELLIPSIS = re.compile(r"\.{3,}|…")
_WORD = re.compile(r"[^\W_]+")
_ORDER = {"required": 0, "preferred": 1, "other": 2}


def _kinds(job_keywords: dict[str, Any]) -> dict[str, str]:
    """Each distinct term with the strongest list it appears in."""
    kinds: dict[str, str] = {}
    for field, kind in (
        ("required_skills", "required"),
        ("preferred_skills", "preferred"),
        ("keywords", "other"),
    ):
        for term in job_keywords.get(field) or []:
            if isinstance(term, str) and term.strip():
                kinds.setdefault(term, kind)
    return kinds


def _band(percentage: float) -> Band:
    if percentage >= STRONG_FROM:
        return "strong"
    return "good" if percentage >= GOOD_FROM else "stretch"


def _title_match(
    resume_data: dict[str, Any] | None, job_keywords: dict[str, Any] | None
) -> float | None:
    if not resume_data or not job_keywords:
        return None
    try:
        title = compute_title_match(resume_data, job_keywords)
    except Exception:  # noqa: BLE001 - a malformed title never hides the report
        return None
    return round(title, 1) if title is not None else None


def _words(text: str) -> str:
    """Letters and digits only, lower case, one space apart: how a line is compared."""
    return " ".join(_WORD.findall(unicodedata.normalize("NFKC", text).casefold()))


def master_text(
    master: dict[str, Any] | None, resume_data: dict[str, Any] | None
) -> str:
    """Everything a line of proof may be copied from: the document and its structured copy."""
    # Imported here: master_cv imports half the services.
    from app.services.master_cv import document_of

    parts = [document_of(master) if master else ""]
    if resume_data:
        parts.append(_extract_all_text(resume_data))
    return "\n".join(part for part in parts if part)


def quote_in_text(quote: str, text: str) -> bool:
    """True when ``quote`` was copied from ``text``.

    Case, punctuation, Markdown marks and line ends are ignored; the words and
    their order are not. A line with "…" in it is checked piece by piece.
    """
    source = _words(text)
    pieces = [_words(piece) for piece in _ELLIPSIS.split(quote)]
    pieces = [piece for piece in pieces if piece]
    if not pieces or not source:
        return False
    spaceless = source.replace(" ", "")
    for piece in pieces:
        if f" {piece} " in f" {source} ":
            continue
        joined = piece.replace(" ", "")
        if len(joined) >= _SPACELESS_FROM and joined in spaceless:
            continue
        return False
    return True


def check_judgements(judgements: list[FitJudgement], text: str) -> list[str]:
    """Why these verdicts cannot be saved; empty when they can.

    ``text`` is the master CV (``master_text``). The agent judges; this only
    holds it to proof: a requirement the CV is said to show carries a line that
    is really in the CV.
    """
    problems: list[str] = []
    if not judgements:
        return ["Give at least one requirement."]
    if len(judgements) > MAX_REQUIREMENTS:
        problems.append(
            f"{len(judgements)} requirements is more than {MAX_REQUIREMENTS}. "
            "Merge the ones that ask for the same thing."
        )
    seen: set[str] = set()
    for number, item in enumerate(judgements, start=1):
        name = " ".join(item.requirement.split())
        label = f'Requirement {number} ("{name[:60]}")'
        if not name:
            problems.append(f"Requirement {number} has no text.")
            continue
        if len(name) > MAX_REQUIREMENT_CHARACTERS:
            problems.append(
                f"{label} is longer than {MAX_REQUIREMENT_CHARACTERS} characters. "
                "Name it in a few of the posting's words."
            )
        key = name.casefold()
        if key in seen:
            problems.append(f"{label} is listed twice.")
        seen.add(key)
        note = (item.note or "").strip()
        if len(note) > MAX_NOTE_CHARACTERS:
            problems.append(
                f"{label}: the note is longer than {MAX_NOTE_CHARACTERS} characters."
            )
        if item.verdict == "missing":
            continue
        evidence = (item.evidence or "").strip()
        if not evidence:
            problems.append(
                f'{label} is "{item.verdict}" without evidence. Copy the line of the '
                'master CV that shows it, or make the verdict "missing".'
            )
            continue
        if len(evidence) > MAX_EVIDENCE_CHARACTERS:
            problems.append(
                f"{label}: the evidence is longer than {MAX_EVIDENCE_CHARACTERS} characters."
            )
        elif not quote_in_text(evidence, text):
            problems.append(
                f"{label}: the evidence is not in the master CV. Copy one line word for "
                'word, or make the verdict "missing".'
            )
        if item.verdict == "partly" and not note:
            problems.append(f'{label} is "partly" without a note on what is missing.')
    return problems


def build_assessment(judgements: list[FitJudgement], resume_id: str) -> dict[str, Any]:
    """What is stored on the job for verdicts that passed ``check_judgements``."""
    return {
        "resume_id": resume_id,
        "judged_at": datetime.now(timezone.utc).isoformat(),
        "requirements": [
            {
                "requirement": " ".join(item.requirement.split()),
                "kind": item.kind,
                "verdict": item.verdict,
                "evidence": (
                    (item.evidence or "").strip() or None
                    if item.verdict != "missing"
                    else None
                ),
                "note": (item.note or "").strip() or None,
            }
            for item in judgements
        ],
    }


def _stored_judgements(assessment: Any) -> list[FitJudgement]:
    """The verdicts in a stored assessment; empty when there is none to trust."""
    if not isinstance(assessment, dict):
        return []
    items = assessment.get("requirements")
    if not isinstance(items, list):
        return []
    try:
        return [FitJudgement.model_validate(item) for item in items]
    except ValidationError:
        return []


def _share(items: list[FitJudgement]) -> float | None:
    if not items:
        return None
    score = sum(
        1.0
        if item.verdict == "shown"
        else PARTLY_WEIGHT
        if item.verdict == "partly"
        else 0.0
        for item in items
    )
    return round(score / len(items) * 100, 1)


def _judged_band(percentage: float, judgements: list[FitJudgement]) -> Band:
    """The band of a judged fit: a must-have the CV lacks keeps it below "strong".

    A posting's duties are often most of its lines, and a CV in the right field
    shows nearly all of them, so the share alone called a fit strong with the
    posting's three core must-haves missing.
    """
    band = _band(percentage)
    lacks_a_must = any(
        item.kind == "required" and item.verdict == "missing" for item in judgements
    )
    return "good" if band == "strong" and lacks_a_must else band


def _judged_report(
    judgements: list[FitJudgement],
    judged_at: str | None,
    title_match: float | None,
) -> FitReport:
    lists: dict[str, list[FitTerm]] = {"shown": [], "partly": [], "missing": []}
    for item in judgements:
        lists[item.verdict].append(
            FitTerm(
                keyword=item.requirement,
                kind=item.kind,
                evidence=item.evidence,
                note=item.note,
            )
        )
    for terms in lists.values():
        # Required first: they are what decides a screening.
        terms.sort(key=lambda term: _ORDER[term.kind])
    percentage = _share(judgements) or 0.0
    return FitReport(
        available=True,
        judged=True,
        judged_at=judged_at,
        match_percentage=percentage,
        required_percentage=_share(
            [item for item in judgements if item.kind == "required"]
        ),
        band=_judged_band(percentage, judgements),
        title_match=title_match,
        strong=lists["shown"],
        partly=lists["partly"],
        gaps=lists["missing"],
        total=len(judgements),
    )


def fit_report(
    resume_data: dict[str, Any] | None,
    job_keywords: dict[str, Any] | None,
    assessment: Any = None,
) -> FitReport:
    """Compare the master CV with a job.

    ``assessment`` is the job's stored judged fit (``job[ASSESSMENT_KEY]``). When
    it is there it is the report; without it the report is the word match of the
    resume against the job's extracted terms.
    """
    judgements = _stored_judgements(assessment)
    if judgements:
        judged_at = assessment.get("judged_at")
        return _judged_report(
            judgements,
            judged_at if isinstance(judged_at, str) else None,
            _title_match(resume_data, job_keywords),
        )
    if not resume_data or not job_keywords:
        return FitReport()
    terms = [term for term in job_keyword_terms(job_keywords) if term.strip()]
    if not terms:
        return FitReport()

    kinds = _kinds(job_keywords)
    text = _extract_all_text(resume_data).lower()
    strong: list[FitTerm] = []
    gaps: list[FitTerm] = []
    for term in terms:
        entry = FitTerm(keyword=term, kind=kinds.get(term, "other"))
        (strong if keyword_in_text(term, text) else gaps).append(entry)

    # Required gaps first: they are what decides a screening.
    gaps.sort(key=lambda item: _ORDER[item.kind])
    strong.sort(key=lambda item: _ORDER[item.kind])

    percentage = round(len(strong) / len(terms) * 100, 1)
    required = [term for term in terms if kinds.get(term) == "required"]
    required_hit = sum(1 for item in strong if item.kind == "required")
    return FitReport(
        available=True,
        match_percentage=percentage,
        required_percentage=(
            round(required_hit / len(required) * 100, 1) if required else None
        ),
        band=_band(percentage),
        title_match=_title_match(resume_data, job_keywords),
        strong=strong,
        gaps=gaps,
        total=len(terms),
    )
