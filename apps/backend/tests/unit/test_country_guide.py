"""Country conventions: lookup, paper size and the fallback for unlisted countries."""

import pytest

from app.services.country_guide import (
    CountryGuide,
    country_guide,
    find_country,
    list_countries,
)


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("Germany", "DE"),
        ("germany", "DE"),
        ("DE", "DE"),
        ("Deutschland", "DE"),
        ("Berlin, Germany", "DE"),
        ("Remote (Germany)", "DE"),
        ("USA", "US"),
        ("United States of America", "US"),
        ("New York, United States", "US"),
        ("UK", "GB"),
        ("London, England", "GB"),
        ("The Netherlands", "NL"),
        ("Dubai", "AE"),
        ("  india  ", "IN"),
        ("日本", "JP"),
    ],
)
def test_finds_a_country_by_code_name_alias_or_place(text: str, code: str) -> None:
    found = find_country(text)
    assert found is not None and found.code == code


@pytest.mark.parametrize(
    "text",
    [
        None,
        "",
        "   ",
        "Atlantis",
        # A code only counts when it stands alone in upper case: these are words.
        "in",
        "it",
        "us",
        "Join us in Lisbon",
        # A name inside a longer word is another place.
        "Indiana",
        "New South Wales",
        "Latin America",
    ],
)
def test_does_not_guess_a_country(text: str | None) -> None:
    assert find_country(text) is None


def test_the_longest_name_wins() -> None:
    """ "United States of America" must not be read as another country's alias."""
    assert find_country("United States of America").code == "US"
    assert find_country("United Arab Emirates").code == "AE"
    assert find_country("United Kingdom").code == "GB"


def test_paper_size_follows_the_country() -> None:
    letter = {guide.code for guide in list_countries() if guide.page_size == "LETTER"}
    assert letter == {"US", "CA", "MX"}
    assert country_guide("Germany").page_size == "A4"


def test_an_unlisted_country_gets_safe_defaults_and_says_so() -> None:
    guide = country_guide("  Portugal ")
    assert guide.known is False
    assert guide.name == "Portugal" and guide.code == ""
    assert guide.page_size == "A4" and guide.photo == "leave_out"
    assert any("No conventions on file" in note for note in guide.notes)


def test_every_guide_is_complete_and_unique() -> None:
    guides = list_countries()
    assert [guide.name for guide in guides] == sorted(guide.name for guide in guides)
    assert len({guide.code for guide in guides}) == len(guides)
    for guide in guides:
        assert guide.known is True
        assert len(guide.code) == 2 and guide.code.isupper()
        assert len(guide.currency) == 3 and guide.currency.isupper()
        assert 1 <= guide.max_pages <= 3
        for field in (
            "document_name",
            "personal_details",
            "language",
            "salary",
            "work_authorization",
        ):
            assert getattr(guide, field).strip(), (guide.name, field)
        # Pay is quoted in the country's own currency.
        assert guide.currency in guide.salary, guide.name


def test_aliases_stay_out_of_the_api_shape() -> None:
    assert "aliases" not in country_guide("Germany").model_dump()
    assert isinstance(country_guide("Germany"), CountryGuide)
