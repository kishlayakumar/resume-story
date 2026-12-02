"""A resume for one job leaves most of a long master CV out, and invents nothing."""

import copy
from typing import Any

import pytest

from app.mcp_server.tools._shared import country_max_pages, tailoring_report
from app.schemas import ResumeData, normalize_resume_data
from app.services.resume_cut import cut_source
from app.services.resume_layout import RESUME_MAX_PAGES

pytestmark = pytest.mark.unit


@pytest.fixture
def master(sample_resume: dict[str, Any]) -> dict[str, Any]:
    """The sample resume as the app stores a master: defaults filled, one custom section."""
    data = copy.deepcopy(sample_resume)
    data["customSections"] = {
        "custom_1": {
            "sectionType": "itemList",
            "items": [
                {
                    "id": 1,
                    "title": "Talks",
                    "years": "2023",
                    "description": ["Spoke at PyCon about API design"],
                },
                {
                    "id": 2,
                    "title": "Open source",
                    "years": "2022",
                    "description": ["Maintained a linting plugin"],
                },
            ],
        },
        "custom_2": {"sectionType": "text", "text": "Volunteer mentor since 2019."},
    }
    data["sectionMeta"] = []
    normalized = ResumeData.model_validate(normalize_resume_data(data)).model_dump()
    order = len(normalized["sectionMeta"])
    for key, name, kind in (
        ("custom_1", "Community", "itemList"),
        ("custom_2", "Volunteering", "text"),
    ):
        normalized["sectionMeta"].append(
            {
                "id": key,
                "key": key,
                "displayName": name,
                "sectionType": kind,
                "isDefault": False,
                "isVisible": True,
                "order": order,
            }
        )
        order += 1
    return ResumeData.model_validate(normalized).model_dump()


def _check(
    master: dict[str, Any], short: dict[str, Any], *, cut: bool = True
) -> dict[str, Any]:
    """The save's check, on the resume as the save tool receives it."""
    received = ResumeData.model_validate(short).model_dump()
    return tailoring_report(master, received, cut=cut)


def _hide(data: dict[str, Any], key: str) -> None:
    for item in data["sectionMeta"]:
        if item["key"] == key:
            item["isVisible"] = False


def test_a_resume_may_leave_out_what_does_not_serve_the_job(
    master: dict[str, Any],
) -> None:
    short = copy.deepcopy(master)
    # One bullet of three stays in the current role, reworded for the posting.
    short["workExperience"][0]["description"] = [
        "Built REST APIs in Python and FastAPI that serve 50K requests/day"
    ]
    # The older role shrinks to its title line.
    short["workExperience"][1]["description"] = []
    # The project and one community item are left out; skills are trimmed.
    short["personalProjects"] = []
    short["customSections"]["custom_1"]["items"].pop(0)
    short["additional"]["technicalSkills"] = ["Python", "FastAPI", "AWS"]
    short["additional"]["awards"] = []
    _hide(short, "custom_2")

    # Without saying so, anything missing is refused, as before.
    assert not _check(master, short, cut=False)["valid"]

    report = _check(master, short)
    assert report["valid"], report["violations"]
    assert report["cuts"] == {
        "bullets_shown": 2,
        "bullets_in_hidden_sections": 0,
        "bullets_in_source": 9,
        "entries_left_out": ["Projects: OpenAPI Generator", "Community: Talks"],
        "list_items_left_out": 4,
        "sections_hidden": ["Volunteering"],
    }
    # The master CV itself is not touched.
    assert len(master["workExperience"][0]["description"]) == 3


def test_every_role_and_degree_stays_on_a_cut_resume(master: dict[str, Any]) -> None:
    short = copy.deepcopy(master)
    short["workExperience"].pop()
    report = _check(master, short)
    assert not report["valid"]
    assert any("workExperience" in violation for violation in report["violations"])

    no_degree = copy.deepcopy(master)
    no_degree["education"] = []
    report = _check(master, no_degree)
    assert not report["valid"]
    assert any("education" in violation for violation in report["violations"])


def test_what_is_kept_is_checked_as_strictly_as_ever(master: dict[str, Any]) -> None:
    def refused(change: Any) -> list[str]:
        short = copy.deepcopy(master)
        short["workExperience"][0]["description"] = [
            "Built REST APIs serving 50K requests/day using Python and FastAPI"
        ]
        change(short)
        report = _check(master, short)
        assert not report["valid"]
        return report["violations"]

    def new_title(data: dict[str, Any]) -> None:
        data["workExperience"][0]["title"] = "Director of Engineering"

    def new_number(data: dict[str, Any]) -> None:
        data["workExperience"][0]["description"][0] += ", cutting latency by 73%"

    def borrowed_number(data: dict[str, Any]) -> None:
        # "3 junior developers" is in a bullet this resume left out.
        data["workExperience"][0]["description"][0] += " with 3 junior developers"

    def new_skill(data: dict[str, Any]) -> None:
        data["additional"]["languages"].append("German (C1)")

    def new_contact(data: dict[str, Any]) -> None:
        data["personalInfo"]["email"] = "someone@else.com"

    def reworded_text_section(data: dict[str, Any]) -> None:
        data["customSections"]["custom_2"]["text"] = "Volunteer mentor since 2012."

    def new_item(data: dict[str, Any]) -> None:
        data["customSections"]["custom_1"]["items"].append(
            {"id": 9, "title": "Keynote", "years": "2024", "description": ["Invented"]}
        )

    for change in (
        new_title,
        new_number,
        borrowed_number,
        new_skill,
        new_contact,
        reworded_text_section,
        new_item,
    ):
        assert refused(change), change.__name__


def test_the_sections_a_resume_cannot_do_without_stay_shown(
    master: dict[str, Any],
) -> None:
    for key in ("summary", "workExperience", "education", "personalInfo"):
        short = copy.deepcopy(master)
        _hide(short, key)
        report = _check(master, short)
        assert not report["valid"], key
        assert report["cuts"]["sections_hidden"] == []
    # Projects, skills and the user's own sections may go.
    short = copy.deepcopy(master)
    for key in ("personalProjects", "custom_1"):
        _hide(short, key)
    report = _check(master, short)
    assert report["valid"], report["violations"]
    assert report["cuts"]["sections_hidden"] == ["Projects", "Community"]
    # Their four bullets stay in the resume but are not on the page: the count the
    # user is given is of what a recruiter will see.
    assert report["cuts"]["bullets_shown"] == 5
    assert report["cuts"]["bullets_in_hidden_sections"] == 4
    assert report["cuts"]["bullets_in_source"] == 9
    # Only what is shown may change in the section list.
    renamed = copy.deepcopy(master)
    renamed["sectionMeta"][-1]["displayName"] = "Giving back"
    assert not _check(master, renamed)["valid"]


def test_a_kept_bullet_is_matched_to_the_bullet_it_came_from(
    master: dict[str, Any],
) -> None:
    short = copy.deepcopy(master)
    # Reworded past easy recognition, but it carries the source bullet's numbers.
    short["workExperience"][1]["description"] = [
        "Raised automated test coverage from 40% to 85% across the codebase"
    ]
    cut, counts = cut_source(master, short)
    assert cut["workExperience"][1]["description"] == [
        "Wrote unit and integration tests improving coverage from 40% to 85%"
    ]
    # One bullet of nine is gone: the payment system line.
    assert (counts["bullets_shown"], counts["bullets_in_source"]) == (8, 9)
    assert _check(master, short)["valid"]


def test_a_cut_keeps_the_sources_own_words(master: dict[str, Any]) -> None:
    short = copy.deepcopy(master)
    short["workExperience"][0]["description"] = ["Something else entirely, 99% made up"]
    short["additional"]["technicalSkills"] = ["Python", "Haskell"]
    cut, _ = cut_source(master, short)
    # Nothing of the candidate's wording enters the cut source.
    assert (
        cut["workExperience"][0]["description"][0]
        in (master["workExperience"][0]["description"])
    )
    assert cut["additional"]["technicalSkills"] == ["Python"]
    assert cut["personalInfo"] == master["personalInfo"]
    assert cut["summary"] == master["summary"]


def test_a_resume_for_a_job_is_two_pages_at_most() -> None:
    assert RESUME_MAX_PAGES == 2
    # A country that accepts three pages still gets two.
    assert country_max_pages({"country": "United Arab Emirates"}) == 2
    assert country_max_pages({"country": "Germany"}) == 2
    # A country the guide does not know gets the same.
    assert country_max_pages({"country": "Atlantis"}) == 2
    # A master CV is not written for a job: no cap.
    assert country_max_pages(None) is None
