"""Render an unsaved resume draft through the real print pipeline to count pages."""

import io
import logging
import time
from collections import OrderedDict
from collections.abc import Callable
from typing import Any
from urllib.parse import urlencode
from uuid import uuid4

from pdfminer.high_level import extract_pages
from pdfminer.layout import LTTextContainer
from pdfminer.pdfpage import PDFPage

from app.ai_budget import AIOperationDeadlineExceeded
from app.config import settings
from app.pdf import PRINT_ERROR_SELECTOR, render_resume_pdf
from app.schemas.models import PageFitSettings
from app.services.bullet_selector import PageMeasureError

logger = logging.getLogger(__name__)


class RenderDraftStore:
    """Short-lived in-memory drafts the print route can fetch by token."""

    def __init__(
        self,
        ttl_seconds: float = 120.0,
        max_entries: int = 32,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._ttl = ttl_seconds
        self._max = max_entries
        self._clock = clock
        self._items: OrderedDict[str, tuple[float, dict[str, Any]]] = OrderedDict()

    def _evict(self) -> None:
        now = self._clock()
        for token in [t for t, (exp, _) in self._items.items() if exp <= now]:
            del self._items[token]
        while len(self._items) > self._max:
            self._items.popitem(last=False)

    def put(self, data: dict[str, Any]) -> str:
        token = uuid4().hex
        self._items[token] = (self._clock() + self._ttl, data)
        self._evict()
        return token

    def get(self, token: str) -> dict[str, Any] | None:
        self._evict()
        item = self._items.get(token)
        return item[1] if item else None

    def discard(self, token: str) -> None:
        self._items.pop(token, None)


render_drafts = RenderDraftStore()


def count_pdf_pages(pdf_bytes: bytes) -> int:
    return len(list(PDFPage.get_pages(io.BytesIO(pdf_bytes))))


#: Points in a millimetre: print margins are in millimetres, a PDF in points.
_POINTS_PER_MM = 72 / 25.4


def page_fills(
    pdf_bytes: bytes, margins: dict[str, int] | None = None
) -> list[float | None]:
    """How far down each page a PDF's text reaches: 0.0 (top) to 1.0 (full).

    A page count alone does not say how much is too much: a resume one line
    over the limit and one a whole page over both read "3 pages". This says
    how much of every page is used, measured inside the print ``margins``
    (millimetres), so a running header or footer in a margin does not count.
    A page with no text to measure is None; a PDF that cannot be read is [].
    """
    # The library warns once per font it cannot size, which says nothing here.
    library_log = logging.getLogger("pdfminer")
    level = library_log.level
    library_log.setLevel(logging.ERROR)
    try:
        layouts = list(extract_pages(io.BytesIO(pdf_bytes)))
    except Exception as e:  # noqa: BLE001 - a measure that fails must not fail the check
        logger.warning("Could not measure the pages: %s", e)
        return []
    finally:
        library_log.setLevel(level)
    top = (margins or {}).get("top", 0) * _POINTS_PER_MM
    bottom = (margins or {}).get("bottom", 0) * _POINTS_PER_MM
    fills: list[float | None] = []
    for layout in layouts:
        box_top = layout.height - top
        usable = box_top - bottom
        # One point of slack: a line that sits on the margin still belongs to the page.
        lowest = min(
            (
                item.y0
                for item in layout
                if isinstance(item, LTTextContainer)
                and item.get_text().strip()
                and item.y1 <= box_top + 1
                and item.y0 >= bottom - 1
            ),
            default=None,
        )
        if lowest is None or usable <= 0:
            fills.append(None)
        else:
            fills.append(round(min(1.0, max(0.0, (box_top - lowest) / usable)), 2))
    return fills


def last_page_fill(
    pdf_bytes: bytes, margins: dict[str, int] | None = None
) -> float | None:
    """``page_fills`` for the last page alone; None when it cannot be measured."""
    fills = page_fills(pdf_bytes, margins)
    return fills[-1] if fills else None


def page_limit(fit: PageFitSettings | None, max_pages: int | None) -> int | None:
    """The page cap that applies: None in CV mode, which reports pages and never caps."""
    return None if fit is not None and fit.cv_mode else max_pages


def print_margins(fit: PageFitSettings) -> dict[str, int]:
    return {
        "top": fit.marginTop,
        "right": fit.marginRight,
        "bottom": fit.marginBottom,
        "left": fit.marginLeft,
    }


def resume_print_url(resume_id: str, fit: PageFitSettings) -> str:
    """Print-route URL for a saved resume (same query as GET /resumes/{id}/pdf)."""
    query = urlencode(fit.to_query())
    return f"{settings.frontend_base_url}/print/resumes/{resume_id}?{query}"


async def measure_page_count(data: dict[str, Any], fit: PageFitSettings) -> int:
    """Render ``data`` with the user's print settings and return its page count."""
    token = render_drafts.put(data)
    try:
        query = urlencode(fit.to_query())
        url = f"{settings.frontend_base_url}/print/resumes/draft?draft={token}&{query}"
        margins = print_margins(fit)
        # Also wait for the print route's error marker so a missing draft fails fast.
        pdf_bytes = await render_resume_pdf(
            url,
            fit.pageSize,
            selector=f".resume-print, {PRINT_ERROR_SELECTOR}",
            margins=margins,
        )
        return count_pdf_pages(pdf_bytes)
    except AIOperationDeadlineExceeded:
        raise
    except Exception as e:
        logger.warning("Draft page measurement failed: %s", e)
        raise PageMeasureError("Draft could not be rendered") from e
    finally:
        render_drafts.discard(token)
