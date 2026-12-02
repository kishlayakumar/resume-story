"""Reading a job posting from a web page, and refusing addresses that are not public."""

import json

import httpx
import pytest
import respx

from app.services import job_fetch
from app.services.job_fetch import (
    JobFetchError,
    fetch_job_posting,
    html_to_text,
    parse_posting,
)
from app.services.language import detect_language

pytestmark = pytest.mark.unit

DESCRIPTION = (
    "<p>We are looking for a platform engineer to run our Kubernetes fleet.</p>"
    "<ul><li>Five years with Go or Rust</li><li>On-call experience</li></ul>"
    "<p>You will work with the security team on hardening and incident response "
    "across three regions, and mentor two junior engineers.</p>"
)
POSTING = {
    "@context": "https://schema.org/",
    "@type": "JobPosting",
    "title": "Platform Engineer",
    "description": DESCRIPTION,
    "hiringOrganization": {"@type": "Organization", "name": "Acme GmbH"},
    "jobLocation": {
        "@type": "Place",
        "address": {
            "@type": "PostalAddress",
            "addressLocality": "Berlin",
            "addressCountry": "DE",
        },
    },
}


def _page(data: object, body: str = "<nav>Jobs Login</nav>") -> str:
    return (
        "<html><head><title>Careers</title>"
        f'<script type="application/ld+json">{json.dumps(data)}</script>'
        f"</head><body>{body}</body></html>"
    )


def test_structured_job_data_gives_title_company_place_and_text() -> None:
    posting = parse_posting(_page(POSTING), "https://jobs.example.com/1")
    assert posting.source == "structured"
    assert posting.role == "Platform Engineer"
    assert posting.company == "Acme GmbH"
    assert posting.location == "Berlin"
    # "DE" is spelled the way the country guide spells it.
    assert posting.country == "Germany"
    assert "- Five years with Go or Rust" in posting.content
    assert "<li>" not in posting.content
    assert posting.language == "en"


def test_job_data_nested_in_a_graph_is_found() -> None:
    graph = {
        "@context": "https://schema.org",
        "@graph": [{"@type": "WebSite"}, POSTING],
    }
    assert parse_posting(_page(graph), "https://x.example").role == "Platform Engineer"


def test_a_page_without_job_data_falls_back_to_its_main_text() -> None:
    body = (
        "<nav>Home Jobs Login</nav><main><h1>Site Reliability Engineer</h1>"
        + "<p>You will keep the payment platform running for four million users.</p>"
        * 5
        + "</main><footer>Imprint</footer><script>track()</script>"
    )
    html = (
        '<html><head><meta property="og:title" content="SRE at Globex">'
        f'<meta property="og:site_name" content="Globex"></head><body>{body}</body></html>'
    )
    posting = parse_posting(html, "https://globex.example/jobs/2")
    assert posting.source == "page"
    assert posting.role == "SRE at Globex"
    assert posting.company == "Globex"
    assert "payment platform" in posting.content
    for noise in ("Login", "Imprint", "track()"):
        assert noise not in posting.content


def test_a_page_with_no_readable_posting_is_refused() -> None:
    with pytest.raises(JobFetchError, match="Paste the posting"):
        parse_posting(
            "<html><body><div id='root'></div></body></html>", "https://x.example"
        )


def test_html_to_text_keeps_lists_and_drops_markup() -> None:
    assert html_to_text(
        "<p>One</p><ul><li>Two</li><li>Three <b>four</b></li></ul>"
    ) == ("One\n\n- Two\n- Three four")


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/job",
        "http://localhost/job",
        "http://10.0.0.5/job",
        "http://192.168.1.10/job",
        "http://169.254.169.254/latest/meta-data/",
        "http://[::1]/job",
        "file:///etc/passwd",
        "ftp://example.com/job",
        "http://user:secret@93.184.216.34/job",
    ],
)
async def test_private_and_non_web_addresses_are_refused(url: str) -> None:
    with pytest.raises(JobFetchError):
        await job_fetch._require_public_host(url)


@respx.mock
async def test_a_public_page_is_fetched_and_read() -> None:
    respx.get("https://93.184.216.34/job").mock(
        return_value=httpx.Response(
            200, html=_page(POSTING), headers={"content-type": "text/html"}
        )
    )
    posting = await fetch_job_posting("93.184.216.34/job")
    assert posting.url == "https://93.184.216.34/job"
    assert posting.company == "Acme GmbH"


@respx.mock
async def test_a_redirect_to_a_private_address_is_refused() -> None:
    respx.get("https://93.184.216.34/job").mock(
        return_value=httpx.Response(
            302, headers={"location": "http://127.0.0.1:8000/admin"}
        )
    )
    internal = respx.get("http://127.0.0.1:8000/admin").mock(
        return_value=httpx.Response(200, html="secret")
    )
    with pytest.raises(JobFetchError, match="public web pages"):
        await fetch_job_posting("https://93.184.216.34/job")
    assert not internal.called


@respx.mock
async def test_a_site_that_blocks_readers_gets_a_clear_message() -> None:
    respx.get("https://93.184.216.34/job").mock(return_value=httpx.Response(403))
    with pytest.raises(JobFetchError, match="refused"):
        await fetch_job_posting("https://93.184.216.34/job")


@respx.mock
async def test_an_oversized_page_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(job_fetch, "MAX_PAGE_BYTES", 100)
    respx.get("https://93.184.216.34/job").mock(
        return_value=httpx.Response(
            200, html="<p>" + "x" * 500 + "</p>", headers={"content-type": "text/html"}
        )
    )
    with pytest.raises(JobFetchError, match="too large"):
        await fetch_job_posting("https://93.184.216.34/job")


@pytest.mark.parametrize(
    ("text", "code"),
    [
        (
            "We are looking for an engineer who will work with our team and build the platform for our customers in the city, and you will have the time to do it well",
            "en",
        ),
        (
            "Wir suchen eine Person, die mit dem Team an der Plattform arbeitet und für die Kunden in der Stadt da ist, und wir bieten dir ein gutes Umfeld für deine Arbeit",
            "de",
        ),
        (
            "Nous recherchons une personne pour travailler avec notre équipe sur la plateforme et pour les clients dans la ville, et vous aurez le temps de bien faire les choses",
            "fr",
        ),
        (
            "Buscamos una persona para trabajar con nuestro equipo en la plataforma y para los clientes de la ciudad, y te ofrecemos el tiempo para hacerlo bien con las herramientas",
            "es",
        ),
        (
            "私たちはプラットフォームを構築するエンジニアを募集しています。チームと協力して働きます。",
            "ja",
        ),
        ("우리는 플랫폼을 구축할 엔지니어를 찾고 있습니다. 팀과 함께 일합니다.", "ko"),
        ("我们正在寻找一名工程师来构建平台,与团队合作。", "zh"),
        ("Python, Go, Kubernetes", None),
    ],
)
def test_the_language_of_a_posting_is_recognised(text: str, code: str | None) -> None:
    assert detect_language(text) == code
