"""The master CV against a job: strong points, gaps and the share of each."""

import copy
from typing import Any

import pytest

from app.schemas.fit import FitJudgement
from app.services.job_fit import (
    MAX_REQUIREMENTS,
    build_assessment,
    check_judgements,
    fit_report,
    quote_in_text,
)

pytestmark = pytest.mark.unit

KEYWORDS: dict[str, Any] = {
    "role": "Platform Engineer",
    "required_skills": ["Python", "Kubernetes", "Go", "Terraform"],
    "preferred_skills": ["Rust"],
    "keywords": ["incident response", "Python"],
}


def _resume(
    sample_resume: dict[str, Any], skills: list[str], bullet: str
) -> dict[str, Any]:
    resume = copy.deepcopy(sample_resume)
    resume["additional"]["technicalSkills"] = skills
    resume["workExperience"][0]["description"] = [bullet]
    for entry in resume["workExperience"][1:]:
        entry["description"] = []
    resume["personalProjects"] = []
    resume["summary"] = ""
    return resume


def test_strong_points_and_gaps_are_split_with_required_gaps_first(
    sample_resume: dict[str, Any],
) -> None:
    resume = _resume(
        sample_resume,
        ["Python", "Kubernetes"],
        "Led incident response for the platform.",
    )
    report = fit_report(resume, KEYWORDS)
    assert report.available
    assert [term.keyword for term in report.strong] == [
        "Python",
        "Kubernetes",
        "incident response",
    ]
    assert [(term.keyword, term.kind) for term in report.gaps] == [
        ("Go", "required"),
        ("Terraform", "required"),
        ("Rust", "preferred"),
    ]
    # Six distinct terms, three covered. "Python" in two lists counts once.
    assert report.total == 6
    assert report.match_percentage == 50.0
    assert report.required_percentage == 50.0
    assert report.band == "good"


def test_the_band_follows_the_share_covered(sample_resume: dict[str, Any]) -> None:
    everything = _resume(
        sample_resume,
        ["Python", "Kubernetes", "Go", "Terraform", "Rust"],
        "Led incident response.",
    )
    assert fit_report(everything, KEYWORDS).band == "strong"
    assert fit_report(everything, KEYWORDS).gaps == []
    little = _resume(sample_resume, ["Python"], "Wrote reports.")
    assert fit_report(little, KEYWORDS).band == "stretch"


def test_a_job_without_requirements_has_no_report(
    sample_resume: dict[str, Any],
) -> None:
    assert not fit_report(sample_resume, None).available
    assert not fit_report(
        sample_resume, {"required_skills": [], "keywords": []}
    ).available
    assert not fit_report(None, KEYWORDS).available


# -- The judged fit: an agent's verdict per requirement, held to proof ----------

MASTER_CV = """\
# Ada Lovelace

## Analytical Engines, Head of Platform
- Ran **Terraform** modules for three data centres on AWS and
  Azure, with 99.5% uptime.
- Renegotiated the hosting contract: twice the capacity for 5% less.
- Go developer for the billing service.
"""


def _judgement(
    requirement: str,
    verdict: str,
    evidence: str | None = None,
    note: str | None = None,
    kind: str = "required",
) -> FitJudgement:
    return FitJudgement.model_validate(
        {
            "requirement": requirement,
            "kind": kind,
            "verdict": verdict,
            "evidence": evidence,
            "note": note,
        }
    )


JUDGED = [
    # The posting's words are nowhere in the CV: a word match calls this a gap.
    _judgement(
        "Infrastructure-as-code",
        "shown",
        "Ran Terraform modules for three data centres on AWS and Azure",
        "Terraform is infrastructure-as-code.",
    ),
    _judgement(
        "Managing vendors and contracts",
        "shown",
        "Renegotiated the hosting contract: twice the capacity for 5% less.",
        kind="preferred",
    ),
    _judgement(
        "Hybrid cloud across three providers",
        "partly",
        "three data centres on AWS and Azure",
        "Two public clouds, no private one.",
    ),
    _judgement("Private cloud on VMware", "missing"),
]


def test_a_requirement_the_cv_shows_in_other_words_counts() -> None:
    assert check_judgements(JUDGED, MASTER_CV) == []
    report = fit_report(None, None, build_assessment(JUDGED, "master-1"))

    assert report.available and report.judged
    assert report.judged_at
    assert [(term.keyword, term.kind) for term in report.strong] == [
        ("Infrastructure-as-code", "required"),
        ("Managing vendors and contracts", "preferred"),
    ]
    assert report.strong[0].evidence == (
        "Ran Terraform modules for three data centres on AWS and Azure"
    )
    assert report.strong[0].note == "Terraform is infrastructure-as-code."
    assert [term.keyword for term in report.partly] == [
        "Hybrid cloud across three providers"
    ]
    assert report.partly[0].note == "Two public clouds, no private one."
    assert [term.keyword for term in report.gaps] == ["Private cloud on VMware"]
    assert report.gaps[0].evidence is None
    assert report.total == 4
    # Two shown and one in part, which counts half: 2.5 of 4.
    assert report.match_percentage == 62.5
    assert report.band == "good"
    # Of the three required ones: one shown, one in part, one missing.
    assert report.required_percentage == 50.0


def test_a_missing_must_have_keeps_the_fit_below_strong() -> None:
    """Fifteen duties shown and three core must-haves missing was called strong."""
    line = "Go developer for the billing service."
    duties = [_judgement(f"Duty {n}", "shown", line, kind="other") for n in range(9)]
    core = _judgement("Private cloud on VMware", "missing")

    lacking = fit_report(None, None, build_assessment([*duties, core], "master-1"))
    assert lacking.match_percentage == 90.0
    assert lacking.band == "good"
    assert lacking.required_percentage == 0.0

    # The same gap in something the posting only wishes for does not cap it.
    wished = _judgement("Private cloud on VMware", "missing", kind="preferred")
    assert (
        fit_report(None, None, build_assessment([*duties, wished], "master-1")).band
        == "strong"
    )
    # Nor does a must-have the CV shows in part.
    part = _judgement("Private cloud on VMware", "partly", line, "Public cloud only.")
    assert (
        fit_report(None, None, build_assessment([*duties, part], "master-1")).band
        == "strong"
    )
    # A duty is not a must-have: it stays out of the required share.
    only_duties = fit_report(None, None, build_assessment(duties, "master-1"))
    assert only_duties.required_percentage is None
    assert [term.kind for term in only_duties.strong] == ["other"] * 9


def test_a_stored_judgement_replaces_the_word_match(
    sample_resume: dict[str, Any],
) -> None:
    resume = _resume(sample_resume, ["Python"], "Wrote reports.")
    assert fit_report(resume, KEYWORDS).band == "stretch"

    judged = fit_report(resume, KEYWORDS, build_assessment(JUDGED, "master-1"))
    assert judged.judged and judged.match_percentage == 62.5
    assert judged.total == 4
    # A stored value nobody can read is not a verdict: the word match stands.
    for broken in (None, {}, {"requirements": "all of them"}, {"requirements": []}):
        report = fit_report(resume, KEYWORDS, broken)
        assert not report.judged and report.band == "stretch"
    half_broken = {"requirements": [{"requirement": "Go", "verdict": "certainly"}]}
    assert not fit_report(resume, KEYWORDS, half_broken).judged


@pytest.mark.parametrize(
    ("quote", "copied"),
    [
        # Case, Markdown marks, punctuation and the line end are not the words.
        ("ran terraform modules for three data centres on AWS and Azure", True),
        ("Ran Terraform modules … 99.5% uptime", True),
        ("Renegotiated the hosting contract", True),
        # A changed word is a different line.
        ("Ran Terraform modules for four data centres", False),
        ("Ran Terraform modules ... on three clouds", False),
        # A short word must be a whole word of the CV.
        ("Go", True),
        ("host", False),
        ("", False),
        ("…", False),
    ],
)
def test_evidence_must_be_copied_from_the_master_cv(quote: str, copied: bool) -> None:
    assert quote_in_text(quote, MASTER_CV) is copied


def test_a_verdict_without_proof_is_not_saved() -> None:
    def problems(*items: FitJudgement) -> str:
        return " | ".join(check_judgements(list(items), MASTER_CV))

    invented = _judgement("Kubernetes", "shown", "Ran Kubernetes for 400 services")
    assert "not in the master CV" in problems(invented)
    assert "Kubernetes" in problems(invented)
    assert "without evidence" in problems(_judgement("Kubernetes", "shown"))
    assert "without evidence" in problems(_judgement("Kubernetes", "partly", " "))
    assert "what is missing" in problems(
        _judgement("Hybrid cloud", "partly", "three data centres on AWS and Azure")
    )
    assert "listed twice" in problems(
        _judgement("VMware", "missing"), _judgement(" vmware ", "missing")
    )
    assert "no text" in problems(_judgement("  ", "missing"))
    assert "longer than" in problems(_judgement("x" * 121, "missing"))
    assert "longer than" in problems(
        _judgement("Go", "shown", "Go developer " + "for the billing service " * 20)
    )
    assert "at least one" in " ".join(check_judgements([], MASTER_CV))
    many = [
        _judgement(f"Requirement {n}", "missing") for n in range(MAX_REQUIREMENTS + 1)
    ]
    assert "Merge" in " ".join(check_judgements(many, MASTER_CV))
    # A gap needs no proof, and what was given for one is not kept.
    gap = _judgement("VMware", "missing", "Go developer")
    assert check_judgements([gap], MASTER_CV) == []
    stored = build_assessment([gap], "master-1")["requirements"][0]
    assert stored["evidence"] is None
