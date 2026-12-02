"""What the applications so far say about the search. No LLM.

Three questions a job seeker cannot answer from single cards: do my
applications get read (reply rate), where do they stop (rejections by stage),
and what do postings keep asking for that my CV does not show (repeated gaps).
"""

from collections import Counter
from datetime import datetime, timezone
from typing import Any

from app.database import Database
from app.schemas.applications import (
    GapCount,
    InsightsResponse,
    LessonNote,
    WaitingApplication,
)
from app.services.job_fit import fit_report
from app.services.reply_signals import REJECTION_STAGES

#: A sent application with no reply for this long is worth a follow-up.
WAITING_DAYS = 14
_AWAITING = ("applied", "no_response")
#: Columns that mean a person answered.
_ANSWERED = ("response", "interview", "accepted")
#: Rejection stages that can only be reached after a person answered.
_ANSWERED_STAGES = ("screen", "interview", "offer")
MAX_GAPS = 8
MAX_WAITING = 5
MAX_LESSONS = 5
#: A stage is named as the one to work on from this many rejections.
FOCUS_FROM = 2


def _days_since(iso_timestamp: str | None, now: datetime) -> int | None:
    if not iso_timestamp:
        return None
    try:
        then = datetime.fromisoformat(iso_timestamp)
    except ValueError:
        return None
    if then.tzinfo is None:
        then = then.replace(tzinfo=timezone.utc)
    return max(0, (now - then).days)


async def build_insights(db: Database, now: datetime | None = None) -> InsightsResponse:
    """Summarise every tracker card."""
    # Imported here: the resumes router imports half the app at module load.
    from app.routers.resumes import _get_original_resume_data, _scorable_job_keywords

    now = now or datetime.now(timezone.utc)
    cards = await db.list_applications()
    by_status = Counter(card["status"] for card in cards)
    sent = [card for card in cards if card["status"] != "saved"]
    rejected = [card for card in cards if card["status"] == "rejected"]
    by_stage = Counter(card.get("rejection_stage") or "resume" for card in rejected)

    replies = sum(1 for card in sent if card["status"] in _ANSWERED) + sum(
        1 for card in rejected if card.get("rejection_stage") in _ANSWERED_STAGES
    )
    interviews = (
        by_status["interview"]
        + by_status["accepted"]
        + sum(
            1
            for card in rejected
            if card.get("rejection_stage") in ("interview", "offer")
        )
    )

    focus = None
    if by_stage:
        stage, count = by_stage.most_common(1)[0]
        if count >= FOCUS_FROM and stage in REJECTION_STAGES:
            focus = stage

    waiting: list[WaitingApplication] = []
    for card in cards:
        if card["status"] not in _AWAITING:
            continue
        days = _days_since(card.get("applied_at"), now)
        if days is not None and days >= WAITING_DAYS:
            waiting.append(
                WaitingApplication(
                    application_id=card["application_id"],
                    company=card.get("company"),
                    role=card.get("role"),
                    days=days,
                )
            )
    waiting.sort(key=lambda item: item.days, reverse=True)

    # Repeated gaps: what the postings ask for that the master CV does not show.
    gaps: Counter[str] = Counter()
    spelling: dict[str, str] = {}
    master = await db.get_master_resume()
    master_data: dict[str, Any] | None = (
        _get_original_resume_data(master) if master else None
    )
    if master_data:
        jobs = await db.get_jobs(sorted({card["job_id"] for card in cards}))
        for job in jobs.values():
            report = fit_report(master_data, _scorable_job_keywords(job))
            for term in report.gaps:
                key = " ".join(term.keyword.lower().split())
                spelling.setdefault(key, term.keyword)
                gaps[key] += 1

    lessons = [
        LessonNote(
            application_id=card["application_id"],
            company=card.get("company"),
            role=card.get("role"),
            rejection_stage=card.get("rejection_stage"),
            lessons=card["lessons"].strip(),
        )
        for card in sorted(rejected, key=lambda c: c["updated_at"], reverse=True)
        if (card.get("lessons") or "").strip()
    ]

    return InsightsResponse(
        total=len(cards),
        by_status=dict(by_status),
        sent=len(sent),
        replies=replies,
        reply_rate=round(replies / len(sent) * 100, 1) if sent else None,
        interviews=interviews,
        offers=by_status["accepted"],
        rejections=len(rejected),
        rejections_by_stage=dict(by_stage),
        focus=focus,
        waiting=waiting[:MAX_WAITING],
        top_gaps=[
            GapCount(keyword=spelling[key], count=count)
            # A gap one posting asks for is that posting's; two or more is a pattern.
            for key, count in gaps.most_common()
            if count >= 2
        ][:MAX_GAPS],
        lessons=lessons[:MAX_LESSONS],
    )
