"""What a recruiter in each country expects from a resume and from pay answers.

Deterministic reference data shared by the coding agent and the web app. It sets
the paper size of exports and tells the writer what to include, what to leave
out and how to quote salary. General hiring practice, not legal advice.
"""

import re
from typing import Literal

from pydantic import BaseModel, Field

PageSize = Literal["A4", "LETTER"]
#: ``leave_out``: a photo counts against the candidate or is never used.
#: ``optional``: common, never required. ``expected``: the format has a photo slot.
PhotoRule = Literal["leave_out", "optional", "expected"]


class CountryGuide(BaseModel):
    """Resume and application conventions for one country."""

    code: str = Field(description="ISO 3166-1 alpha-2 code; empty when unknown.")
    name: str
    known: bool = Field(
        default=True,
        description="False for the generic fallback of an unlisted country.",
    )
    document_name: str = Field(description="What the document is called there.")
    page_size: PageSize
    max_pages: int = Field(description="Longest length a recruiter there accepts.")
    photo: PhotoRule
    personal_details: str
    language: str
    salary: str = Field(description="How pay is quoted when a recruiter asks.")
    currency: str = Field(description="ISO 4217 code; empty when unknown.")
    work_authorization: str
    layout: str = Field(
        default="swiss-single",
        description=(
            "The resume layout to recommend there. One column everywhere so far: "
            "it is what screening software reads in order."
        ),
    )
    notes: list[str] = Field(default_factory=list)
    aliases: list[str] = Field(default_factory=list, exclude=True)


_NO_PERSONAL = "Leave out date of birth, age, marital status and nationality."

_GUIDES: tuple[CountryGuide, ...] = (
    CountryGuide(
        code="US",
        name="United States",
        document_name="Resume",
        page_size="LETTER",
        max_pages=2,
        photo="leave_out",
        personal_details=_NO_PERSONAL,
        language="English, US spelling.",
        salary="Annual base salary in USD. State bonus and equity separately.",
        currency="USD",
        work_authorization=(
            "Say whether you are authorized to work in the US or need visa "
            "sponsorship (for example H-1B)."
        ),
        notes=["One page suits a short career; two is the limit for a long one."],
        aliases=["USA", "U.S.", "U.S.A.", "United States of America"],
    ),
    CountryGuide(
        code="CA",
        name="Canada",
        document_name="Resume",
        page_size="LETTER",
        max_pages=2,
        photo="leave_out",
        personal_details=_NO_PERSONAL,
        language="English, Canadian spelling. French for roles in Quebec.",
        salary="Annual base salary in CAD.",
        currency="CAD",
        work_authorization=(
            "Say whether you are a citizen or permanent resident, or which work "
            "permit you hold or need."
        ),
    ),
    CountryGuide(
        code="GB",
        name="United Kingdom",
        document_name="CV",
        page_size="A4",
        max_pages=2,
        photo="leave_out",
        personal_details=_NO_PERSONAL,
        language="English, British spelling.",
        salary="Annual gross salary in GBP.",
        currency="GBP",
        work_authorization=(
            "Say whether you have the right to work in the UK or need Skilled "
            "Worker visa sponsorship."
        ),
        aliases=["UK", "U.K.", "Great Britain", "Britain", "England", "Scotland"],
    ),
    CountryGuide(
        code="IE",
        name="Ireland",
        document_name="CV",
        page_size="A4",
        max_pages=2,
        photo="leave_out",
        personal_details=_NO_PERSONAL,
        language="English, British spelling.",
        salary="Annual gross salary in EUR.",
        currency="EUR",
        work_authorization=(
            "Say whether you are an EU or EEA citizen or need an employment permit "
            "(for example the Critical Skills Employment Permit)."
        ),
    ),
    CountryGuide(
        code="DE",
        name="Germany",
        document_name="Lebenslauf (CV)",
        page_size="A4",
        max_pages=2,
        photo="optional",
        personal_details=(
            "Date of birth and nationality are traditional but optional. Leave out "
            "marital status and religion."
        ),
        language="German, unless the posting is written in English or asks for it.",
        salary="Annual gross salary in EUR (Bruttojahresgehalt).",
        currency="EUR",
        work_authorization=(
            "Say whether you are an EU citizen or need a work permit (for example "
            "the EU Blue Card)."
        ),
        notes=[
            "Reverse-chronological with month and year on every position, and no "
            "unexplained gaps.",
            "A third page is accepted for a long career.",
        ],
        aliases=["Deutschland"],
    ),
    CountryGuide(
        code="AT",
        name="Austria",
        document_name="Lebenslauf (CV)",
        page_size="A4",
        max_pages=2,
        photo="optional",
        personal_details=(
            "Date of birth and nationality are traditional but optional. Leave out "
            "marital status and religion."
        ),
        language="German, unless the posting is written in English or asks for it.",
        salary="Annual gross salary in EUR. Pay is usually split into 14 instalments.",
        currency="EUR",
        work_authorization=(
            "Say whether you are an EU citizen or need a permit (for example the "
            "Red-White-Red Card)."
        ),
        aliases=["Österreich", "Oesterreich"],
    ),
    CountryGuide(
        code="CH",
        name="Switzerland",
        document_name="CV",
        page_size="A4",
        max_pages=2,
        photo="optional",
        personal_details=(
            "Nationality and residence permit type are commonly stated. Date of "
            "birth is common but optional."
        ),
        language=(
            "The language of the posting: German, French or Italian by region, or "
            "English at international employers."
        ),
        salary="Annual gross salary in CHF.",
        currency="CHF",
        work_authorization=(
            "Say whether you are a Swiss, EU or EFTA citizen, or which residence "
            "permit you hold or need (B or L)."
        ),
        aliases=["Schweiz", "Suisse", "Svizzera"],
    ),
    CountryGuide(
        code="FR",
        name="France",
        document_name="CV",
        page_size="A4",
        max_pages=2,
        photo="optional",
        personal_details="Leave out marital status and age. A photo is optional.",
        language="French, unless the posting is written in English.",
        salary="Annual gross salary in EUR (brut annuel).",
        currency="EUR",
        work_authorization=(
            "Say whether you are an EU citizen or need a work permit (for example "
            "the talent residence permit, passeport talent)."
        ),
        notes=["One page is the norm for a career under ten years."],
    ),
    CountryGuide(
        code="NL",
        name="Netherlands",
        document_name="CV",
        page_size="A4",
        max_pages=2,
        photo="optional",
        personal_details=_NO_PERSONAL,
        language="Dutch or English. English is widely accepted at international employers.",
        salary=(
            "Gross salary in EUR, monthly or annual. Say whether it includes the 8% "
            "holiday allowance."
        ),
        currency="EUR",
        work_authorization=(
            "Say whether you are an EU citizen or need sponsorship as a highly "
            "skilled migrant (kennismigrant)."
        ),
        aliases=["The Netherlands", "Holland", "Nederland"],
    ),
    CountryGuide(
        code="ES",
        name="Spain",
        document_name="CV",
        page_size="A4",
        max_pages=2,
        photo="optional",
        personal_details="A photo is common. Leave out marital status and ID numbers.",
        language="Spanish, unless the posting is written in English.",
        salary="Annual gross salary in EUR (bruto anual).",
        currency="EUR",
        work_authorization="Say whether you are an EU citizen or need a work permit.",
        aliases=["España", "Espana"],
    ),
    CountryGuide(
        code="IT",
        name="Italy",
        document_name="CV",
        page_size="A4",
        max_pages=2,
        photo="optional",
        personal_details="Date of birth and nationality are common but optional.",
        language="Italian, unless the posting is written in English.",
        salary="Annual gross salary in EUR (RAL, retribuzione annua lorda).",
        currency="EUR",
        work_authorization="Say whether you are an EU citizen or need a work permit.",
        notes=[
            "Recruiters expect a closing line that consents to the processing of "
            "personal data under GDPR (Regulation EU 2016/679)."
        ],
        aliases=["Italia"],
    ),
    CountryGuide(
        code="PL",
        name="Poland",
        document_name="CV",
        page_size="A4",
        max_pages=2,
        photo="optional",
        personal_details="A photo is common. Leave out marital status and ID numbers.",
        language="Polish, or English at international employers.",
        salary=(
            "Monthly gross salary in PLN. Say whether it is an employment contract "
            "or B2B."
        ),
        currency="PLN",
        work_authorization="Say whether you are an EU citizen or need a work permit.",
        notes=[
            "Employers expect a closing clause that consents to the processing of "
            "personal data under GDPR (RODO)."
        ],
        aliases=["Polska"],
    ),
    CountryGuide(
        code="SE",
        name="Sweden",
        document_name="CV",
        page_size="A4",
        max_pages=2,
        photo="optional",
        personal_details="Leave out the personal identity number and marital status.",
        language="Swedish or English. English is common in technology roles.",
        salary="Monthly gross salary in SEK.",
        currency="SEK",
        work_authorization="Say whether you are an EU citizen or need a work permit.",
        aliases=["Sverige"],
    ),
    CountryGuide(
        code="AE",
        name="United Arab Emirates",
        document_name="CV",
        page_size="A4",
        max_pages=3,
        photo="optional",
        personal_details=(
            "Nationality, visa status and current location are commonly stated. A "
            "photo is common."
        ),
        language="English.",
        salary=(
            "Monthly salary in AED. Say whether housing and transport allowances "
            "are included."
        ),
        currency="AED",
        work_authorization=(
            "State your current visa status. The employer sponsors the employment visa."
        ),
        aliases=["UAE", "U.A.E.", "Emirates", "Dubai", "Abu Dhabi"],
    ),
    CountryGuide(
        code="IN",
        name="India",
        document_name="Resume",
        page_size="A4",
        max_pages=2,
        photo="leave_out",
        personal_details=(
            "Leave out date of birth, marital status, parents' names and full "
            "postal address."
        ),
        language="English.",
        salary=(
            "Annual CTC in INR, quoted in lakhs (LPA). Recruiters ask for current "
            "CTC, expected CTC and notice period together."
        ),
        currency="INR",
        work_authorization="Indian citizens need none. Others need an employment visa.",
        notes=["A third page is accepted for a long career."],
        aliases=["Bharat"],
    ),
    CountryGuide(
        code="SG",
        name="Singapore",
        document_name="Resume",
        page_size="A4",
        max_pages=2,
        photo="optional",
        personal_details=(
            "Nationality and residency status (citizen, permanent resident or pass "
            "held) are commonly stated."
        ),
        language="English.",
        salary="Monthly gross salary in SGD.",
        currency="SGD",
        work_authorization=(
            "Say whether you are a citizen or permanent resident, or need an "
            "Employment Pass."
        ),
    ),
    CountryGuide(
        code="AU",
        name="Australia",
        document_name="Resume",
        page_size="A4",
        max_pages=3,
        photo="leave_out",
        personal_details=_NO_PERSONAL,
        language="English, Australian spelling.",
        salary="Annual salary in AUD. Say whether it includes superannuation.",
        currency="AUD",
        work_authorization=(
            "Say whether you are a citizen or permanent resident, or which visa "
            "you hold or need (for example employer sponsorship, subclass 482)."
        ),
    ),
    CountryGuide(
        code="NZ",
        name="New Zealand",
        document_name="CV",
        page_size="A4",
        max_pages=3,
        photo="leave_out",
        personal_details=_NO_PERSONAL,
        language="English, New Zealand spelling.",
        salary="Annual salary in NZD.",
        currency="NZD",
        work_authorization=(
            "Say whether you are a citizen or resident, or which visa you hold or "
            "need (for example the Accredited Employer Work Visa)."
        ),
    ),
    CountryGuide(
        code="JP",
        name="Japan",
        document_name="Shokumu keirekisho (career history)",
        page_size="A4",
        max_pages=2,
        photo="expected",
        personal_details=(
            "The rirekisho carries date of birth, address and a photo in fixed fields."
        ),
        language=(
            "Japanese, unless the employer is international and the posting is "
            "written in English."
        ),
        salary="Annual gross salary in JPY (nenshu).",
        currency="JPY",
        work_authorization=(
            "State your status of residence, or that you need a work visa (for "
            "example Engineer/Specialist in Humanities/International Services)."
        ),
        notes=[
            "Japanese employers expect two documents: the rirekisho, a "
            "fixed-format personal history with a photo, and the shokumu "
            "keirekisho, a free-form career history. This app writes the second. "
            "An English resume replaces both at international employers."
        ],
        aliases=["Nippon", "Nihon", "日本"],
    ),
    CountryGuide(
        code="BR",
        name="Brazil",
        document_name="Currículo",
        page_size="A4",
        max_pages=2,
        photo="leave_out",
        personal_details="Leave out ID numbers (CPF, RG), marital status and a photo.",
        language="Portuguese, unless the posting is written in English.",
        salary="Monthly gross salary in BRL. Say whether it is CLT or PJ.",
        currency="BRL",
        work_authorization="Say whether you are a citizen or resident, or need a work visa.",
        aliases=["Brasil"],
    ),
    CountryGuide(
        code="MX",
        name="Mexico",
        document_name="CV",
        page_size="LETTER",
        max_pages=2,
        photo="optional",
        personal_details="Leave out ID numbers (CURP, RFC) and marital status.",
        language="Spanish, unless the posting is written in English.",
        salary="Monthly gross salary in MXN.",
        currency="MXN",
        work_authorization="Say whether you are a citizen or resident, or need a work visa.",
        aliases=["México"],
    ),
)

_BY_CODE: dict[str, CountryGuide] = {guide.code: guide for guide in _GUIDES}


def _fold(text: str) -> str:
    return " ".join(text.casefold().split())


# Every spelling a user or a job posting may use, longest first, so that
# "United States of America" wins over "America".
_NAMES: list[tuple[str, CountryGuide]] = sorted(
    (
        (_fold(label), guide)
        for guide in _GUIDES
        for label in (guide.name, *guide.aliases)
    ),
    key=lambda pair: len(pair[0]),
    reverse=True,
)


def list_countries() -> list[CountryGuide]:
    """Every country with conventions on file, by name."""
    return sorted(_GUIDES, key=lambda guide: guide.name)


def find_country(text: str | None) -> CountryGuide | None:
    """The guide for a country code, name or a place that names one, else None.

    ``"DE"``, ``"germany"`` and ``"Berlin, Germany"`` all find Germany. A code
    must stand alone and in upper case, so ordinary words ("in", "it", "us")
    never match one.
    """
    if not text or not text.strip():
        return None
    stripped = text.strip()
    if stripped in _BY_CODE:
        return _BY_CODE[stripped]
    folded = _fold(stripped)
    for label, guide in _NAMES:
        if re.search(rf"(?<!\w){re.escape(label)}(?!\w)", folded):
            return guide
    return None


def country_guide(text: str | None) -> CountryGuide:
    """The guide for ``text``, or generic guidance when the country is not on file."""
    found = find_country(text)
    if found is not None:
        return found
    name = " ".join((text or "").split())
    return CountryGuide(
        code="",
        name=name,
        known=False,
        document_name="CV",
        page_size="A4",
        max_pages=2,
        photo="leave_out",
        personal_details=_NO_PERSONAL,
        language="The language the posting is written in.",
        salary="Annual gross salary in the local currency.",
        currency="",
        work_authorization=(
            "Say whether you already have the right to work there or need a work "
            "permit."
        ),
        notes=[
            "No conventions on file for this country, so these are safe defaults. "
            "Check a local source before sending."
        ],
    )
