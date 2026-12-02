"""Read a job posting from its web page.

Most job boards embed the posting as schema.org ``JobPosting`` data (it is what
puts them in Google's job search), so that is read first: it gives the title,
the employer, the place and the full description without guessing. A page
without it falls back to its visible text.

The address is fetched from this server, so it is restricted to public web
pages: http(s) only, no private, loopback or link-local hosts, on every
redirect hop, with a size cap and a deadline.
"""

import asyncio
import ipaddress
import json
import logging
import re
import socket
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpx
from pydantic import BaseModel

from app.ai_limits import MAX_JOB_CHARACTERS
from app.services.country_guide import find_country
from app.services.language import detect_language

logger = logging.getLogger(__name__)

MAX_PAGE_BYTES = 3 * 1024 * 1024
FETCH_TIMEOUT_SECONDS = 15.0
MAX_REDIRECTS = 5
MIN_POSTING_CHARACTERS = 200
# A browser-like agent: many boards answer an unknown client with an empty page.
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/126.0 Safari/537.36"
)


class JobFetchError(Exception):
    """The page could not be turned into a job posting; the message is for the user."""


class FetchedPosting(BaseModel):
    """A job posting read from a web page."""

    url: str
    content: str
    role: str | None = None
    company: str | None = None
    location: str | None = None
    country: str | None = None
    language: str | None = None
    #: "structured" when the page carried JobPosting data, else "page".
    source: str = "page"


# -- Address checks ----------------------------------------------------------


def _is_public(address: str) -> bool:
    try:
        return ipaddress.ip_address(address.split("%", 1)[0]).is_global
    except ValueError:
        return False


async def _require_public_host(url: str) -> None:
    """Refuse an address that is not a public http(s) page."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise JobFetchError("Enter a web address that starts with http:// or https://.")
    if parts.username or parts.password:
        raise JobFetchError("Remove the user name and password from the address.")
    host = parts.hostname
    try:
        ipaddress.ip_address(host)
        addresses = [host]
    except ValueError:
        try:
            infos = await asyncio.get_running_loop().getaddrinfo(
                host, parts.port or 443, type=socket.SOCK_STREAM
            )
        except OSError as e:
            raise JobFetchError("That address could not be found.") from e
        addresses = [str(info[4][0]) for info in infos]
    if not addresses or not all(_is_public(address) for address in addresses):
        raise JobFetchError("Only public web pages can be read.")


def _require_public_peer(response: httpx.Response) -> None:
    """Refuse a response that came from a private address after all.

    The host is resolved again when the connection opens; this closes the gap
    between the check above and that second lookup.
    """
    stream = response.extensions.get("network_stream")
    if stream is None:
        return
    peer = stream.get_extra_info("server_addr")
    if peer and not _is_public(str(peer[0])):
        raise JobFetchError("Only public web pages can be read.")


# -- HTML to text ------------------------------------------------------------

_SKIPPED = frozenset(
    "script style noscript svg template iframe nav header footer form button "
    "select aside".split()
)
_BLOCKS = frozenset(
    "p div section article main br li ul ol h1 h2 h3 h4 h5 h6 tr table "
    "blockquote dt dd".split()
)
# Elements that never have a closing tag, so they must not change nesting depth.
_VOID = frozenset("br hr img input meta link source area base col embed wbr".split())


class _TextExtractor(HTMLParser):
    """Visible text of a page, one block per line, list items as "- " lines."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.title_parts: list[str] = []
        self.meta: dict[str, str] = {}
        self.json_ld: list[str] = []
        self._skip_depth = 0
        self._in_title = False
        self._in_json_ld = False
        self._json_buffer: list[str] = []
        # Text inside <main> or <article>, preferred over the whole page.
        self.main_parts: list[str] = []
        self._main_depth = 0

    def _emit(self, text: str) -> None:
        self.parts.append(text)
        if self._main_depth:
            self.main_parts.append(text)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {key: value or "" for key, value in attrs}
        if tag == "script" and "ld+json" in values.get("type", "").lower():
            self._in_json_ld = True
            self._json_buffer = []
            return
        if tag == "meta":
            name = (values.get("property") or values.get("name") or "").lower()
            if name and values.get("content"):
                self.meta.setdefault(name, values["content"].strip())
            return
        if tag == "title":
            self._in_title = True
            return
        if tag in _VOID:
            if tag == "br":
                self._emit("\n")
            return
        if tag in _SKIPPED:
            self._skip_depth += 1
            return
        if self._skip_depth:
            return
        if tag in ("main", "article"):
            self._main_depth += 1
        if tag == "li":
            self._emit("\n- ")
        elif tag in _BLOCKS:
            self._emit("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag == "script" and self._in_json_ld:
            self._in_json_ld = False
            self.json_ld.append("".join(self._json_buffer))
            return
        if tag == "title":
            self._in_title = False
            return
        if tag in _VOID:
            return
        if tag in _SKIPPED:
            self._skip_depth = max(0, self._skip_depth - 1)
            return
        if self._skip_depth:
            return
        # A list item's line already ended where the next item or the list ends.
        if tag in _BLOCKS and tag != "li":
            self._emit("\n")
        if tag in ("main", "article"):
            self._main_depth = max(0, self._main_depth - 1)

    def handle_data(self, data: str) -> None:
        if self._in_json_ld:
            self._json_buffer.append(data)
        elif self._in_title:
            self.title_parts.append(data)
        elif not self._skip_depth:
            self._emit(data)


def _tidy(parts: list[str]) -> str:
    lines = [
        re.sub(r"[ \t\xa0]+", " ", line).strip() for line in "".join(parts).split("\n")
    ]
    out: list[str] = []
    for line in lines:
        if line in ("", "-"):
            if out and out[-1] != "":
                out.append("")
            continue
        out.append(line)
    return "\n".join(out).strip()


def html_to_text(html: str) -> str:
    """The readable text of an HTML fragment (a posting's description)."""
    parser = _TextExtractor()
    parser.feed(html)
    parser.close()
    return _tidy(parser.parts)


# -- Structured JobPosting data ----------------------------------------------


def _find_job_posting(node: Any) -> dict[str, Any] | None:
    """The first schema.org JobPosting object anywhere in parsed JSON-LD."""
    if isinstance(node, list):
        for item in node:
            found = _find_job_posting(item)
            if found:
                return found
        return None
    if not isinstance(node, dict):
        return None
    kind = node.get("@type")
    kinds = kind if isinstance(kind, list) else [kind]
    if "JobPosting" in kinds:
        return node
    for value in node.values():
        if isinstance(value, (dict, list)):
            found = _find_job_posting(value)
            if found:
                return found
    return None


def _text(value: Any) -> str | None:
    """A JSON-LD value that may be a string or an object with a name."""
    if isinstance(value, str):
        return value.strip() or None
    if isinstance(value, dict):
        return _text(value.get("name"))
    if isinstance(value, list) and value:
        return _text(value[0])
    return None


def _place(posting: dict[str, Any]) -> tuple[str | None, str | None]:
    """(city or region, country) of a posting's first location."""
    location = posting.get("jobLocation")
    if isinstance(location, list):
        location = location[0] if location else None
    address = location.get("address") if isinstance(location, dict) else None
    if isinstance(address, str):
        return address.strip() or None, None
    if not isinstance(address, dict):
        if str(posting.get("jobLocationType") or "").upper() == "TELECOMMUTE":
            return "Remote", _text(posting.get("applicantLocationRequirements"))
        return None, None
    city = _text(address.get("addressLocality")) or _text(address.get("addressRegion"))
    return city, _text(address.get("addressCountry"))


def _from_structured(posting: dict[str, Any]) -> dict[str, str | None] | None:
    description = posting.get("description")
    if not isinstance(description, str) or not description.strip():
        return None
    content = html_to_text(description)
    if len(content) < MIN_POSTING_CHARACTERS:
        return None
    city, country = _place(posting)
    return {
        "content": content,
        "role": _text(posting.get("title")),
        "company": _text(posting.get("hiringOrganization")),
        "location": city,
        "country": country,
    }


# -- Public API --------------------------------------------------------------


def parse_posting(html: str, url: str) -> FetchedPosting:
    """Turn a fetched page into a posting. Raises JobFetchError when it holds none."""
    parser = _TextExtractor()
    parser.feed(html)
    parser.close()

    details: dict[str, str | None] | None = None
    for block in parser.json_ld:
        try:
            data = json.loads(block)
        except ValueError:
            continue
        posting = _find_job_posting(data)
        details = _from_structured(posting) if posting else None
        if details:
            break

    source = "structured"
    if details is None:
        source = "page"
        main = _tidy(parser.main_parts)
        content = main if len(main) >= MIN_POSTING_CHARACTERS else _tidy(parser.parts)
        if len(content) < MIN_POSTING_CHARACTERS:
            raise JobFetchError(
                "This page shows no job posting to this app. It may need a login "
                "or load its text with JavaScript. Paste the posting's text instead."
            )
        title = parser.meta.get("og:title") or " ".join(
            "".join(parser.title_parts).split()
        )
        details = {
            "content": content,
            "role": title or None,
            "company": parser.meta.get("og:site_name"),
            "location": None,
            "country": None,
        }

    content = (details["content"] or "")[:MAX_JOB_CHARACTERS]
    known = find_country(details["country"]) or find_country(details["location"])
    return FetchedPosting(
        url=url,
        content=content,
        role=details["role"],
        company=details["company"],
        location=details["location"],
        country=known.name if known else details["country"],
        language=detect_language(content),
        source=source,
    )


async def _read_capped(response: httpx.Response) -> bytes:
    body = bytearray()
    async for chunk in response.aiter_bytes():
        body.extend(chunk)
        if len(body) > MAX_PAGE_BYTES:
            raise JobFetchError("That page is too large to read.")
    return bytes(body)


async def fetch_job_posting(url: str) -> FetchedPosting:
    """Fetch a public job page and read the posting on it."""
    current = url.strip()
    if not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", current):
        current = f"https://{current}"
    try:
        async with httpx.AsyncClient(
            timeout=FETCH_TIMEOUT_SECONDS,
            follow_redirects=False,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.5",
                "Accept-Language": "en;q=0.9,*;q=0.5",
            },
        ) as client:
            for _ in range(MAX_REDIRECTS + 1):
                await _require_public_host(current)
                async with client.stream("GET", current) as response:
                    _require_public_peer(response)
                    if response.is_redirect:
                        target = response.headers.get("location")
                        if not target:
                            raise JobFetchError("That page could not be read.")
                        current = urljoin(current, target)
                        continue
                    if response.status_code in (401, 403, 429):
                        raise JobFetchError(
                            "That site refused to show the posting to this app. "
                            "Paste the posting's text instead."
                        )
                    if response.status_code >= 400:
                        raise JobFetchError(
                            f"That page answered with an error ({response.status_code})."
                        )
                    kind = response.headers.get("content-type", "").lower()
                    if kind and "html" not in kind and "text/plain" not in kind:
                        raise JobFetchError(
                            "That address is not a web page. Paste the posting's text instead."
                        )
                    body = await _read_capped(response)
                    text = body.decode(response.encoding or "utf-8", errors="replace")
                    if "text/plain" in kind:
                        text = f"<main><p>{text}</p></main>"
                    return parse_posting(text, current)
            raise JobFetchError("That address redirects too many times.")
    except httpx.TimeoutException as e:
        raise JobFetchError("That page took too long to answer.") from e
    except httpx.HTTPError as e:
        logger.warning("Job page fetch failed: %s", type(e).__name__)
        raise JobFetchError("That page could not be reached.") from e
