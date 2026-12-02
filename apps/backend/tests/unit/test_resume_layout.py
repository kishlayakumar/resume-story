"""Which layout a resume gets, and how long it may be."""

import pytest

from app.mcp_server.tools._shared import tailored_template_settings
from app.services.country_guide import country_guide, find_country
from app.services.resume_layout import (
    DEFAULT_LAYOUT,
    OFFERED_LAYOUTS,
    layout_advice,
    recommended_layout,
)

pytestmark = pytest.mark.unit


def test_a_resume_for_a_job_gets_its_countrys_layout_and_two_pages() -> None:
    advice = layout_advice({"country": "United Arab Emirates"})
    assert advice.tailored is True
    assert advice.template == "swiss-single"
    # The best fit leads the short list on offer; nothing is offered twice.
    assert advice.offered[0] == advice.template
    assert sorted(advice.offered) == sorted(OFFERED_LAYOUTS)
    # Two pages, though recruiters there accept three.
    assert find_country("AE").max_pages == 3 and advice.max_pages == 2
    assert (advice.country, advice.country_code) == ("United Arab Emirates", "AE")
    assert advice.page_size == "A4" and advice.photo == "optional"
    # Paper and photo follow the country.
    us = layout_advice({"country": "US"})
    assert (us.page_size, us.photo) == ("LETTER", "leave_out")


def test_a_master_cv_has_no_page_limit_and_no_country() -> None:
    advice = layout_advice(None)
    assert advice.tailored is False and advice.max_pages is None
    assert advice.template == DEFAULT_LAYOUT
    assert advice.country is None and advice.page_size is None


def test_a_country_that_is_not_on_file_still_gets_a_layout() -> None:
    advice = layout_advice({"country": "Atlantis"})
    assert advice.template == DEFAULT_LAYOUT and advice.max_pages == 2
    assert advice.country == "Atlantis" and advice.country_code is None


def test_the_layout_is_the_countrys_to_set(monkeypatch: pytest.MonkeyPatch) -> None:
    """One column everywhere today; a country's own convention changes one field."""
    germany = find_country("DE")
    assert germany is not None and germany.layout == "swiss-single"
    monkeypatch.setattr(germany, "layout", "swiss-two-column")
    assert recommended_layout({"country": "Germany"}) == "swiss-two-column"
    advice = layout_advice({"country": "Germany"})
    assert advice.offered[0] == "swiss-two-column"
    assert sorted(advice.offered) == sorted(OFFERED_LAYOUTS)
    # The guide the user reads says which layout that is.
    assert country_guide("Germany").layout == "swiss-two-column"


def test_every_layout_on_offer_and_every_countrys_layout_exists() -> None:
    from app.schemas.models import TemplateSettings

    known = set(TemplateSettings.model_fields["template"].annotation.__args__)
    assert set(OFFERED_LAYOUTS) <= known
    for code in ("US", "DE", "AE", "JP", "IN", "BR", "FR"):
        guide = find_country(code)
        assert guide is not None and guide.layout in OFFERED_LAYOUTS, code


def test_a_new_resume_for_a_job_takes_the_recommended_layout() -> None:
    job = {"country": "Germany"}
    # A master CV never formatted: the country's layout and paper.
    fresh = tailored_template_settings({}, job)
    assert fresh is not None
    assert (fresh["template"], fresh["pageSize"]) == ("swiss-single", "A4")
    # A layout the builder no longer offers does not carry over to new resumes.
    old = tailored_template_settings({"template_settings": {"template": "vivid"}}, job)
    assert old is not None and old["template"] == "swiss-single"
    # A layout the user chose from those on offer stands.
    kept = tailored_template_settings(
        {"template_settings": {"template": "latex", "pageSize": "LETTER"}}, job
    )
    assert kept is not None
    assert (kept["template"], kept["pageSize"]) == ("latex", "A4")
