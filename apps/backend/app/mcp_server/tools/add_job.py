import logging
from typing import Any

from mcp.server.mcpserver.exceptions import ToolError

from app.ai_limits import MAX_JOB_CHARACTERS
from app.database import db
from app.mcp_server.tools._shared import (
    JOB_DETAIL_FIELDS,
    JobKeywords,
    guard,
    job_view,
    keyword_updates,
)
from app.services.country_guide import find_country
from app.services.language import detect_language

logger = logging.getLogger(__name__)


@guard
async def add_job(
    job_description: str,
    company: str | None = None,
    role: str | None = None,
    country: str | None = None,
    location: str | None = None,
    keywords: JobKeywords | None = None,
    source_url: str | None = None,
    language: str | None = None,
    translation: str | None = None,
    track: bool = True,
) -> dict[str, Any]:
    """Store a job description in any language and put it on the tracker in Saved. Pass the keywords you extracted to enable scoring.

    role is the posting's job title (title match is scored on it). country is where the user
    is applying ("Germany", "DE"): the result's country_guide then says what a recruiter there
    expects, and exports use that country's paper size. location is the city or "Remote".
    source_url is the posting's link. For a posting that is not in English, pass language
    (ISO 639-1 code of the original) and translation (its English version, for the user to
    read). The result's application_id is the tracker card; track=false stores the job only.
    """
    content = job_description.strip()
    if not content:
        raise ToolError("job_description must not be empty.")
    if len(content) > MAX_JOB_CHARACTERS:
        raise ToolError(f"job_description exceeds {MAX_JOB_CHARACTERS} characters.")
    # An argument wins over the same field inside keywords, and is copied into
    # them: title match is scored on job_keywords["role"].
    details = {
        field: value.strip()
        for field, value in zip(JOB_DETAIL_FIELDS, (company, role, country, location))
        if value and value.strip()
    }
    if "country" in details:
        # One spelling per country, so "DE", "germany" and "Deutschland" group together.
        known = find_country(details["country"])
        details["country"] = known.name if known else details["country"]
    metadata = (
        keyword_updates(content, keywords.model_copy(update=details))
        if keywords
        else {}
    )
    metadata.update(details)
    if source_url and source_url.strip():
        metadata["source_url"] = source_url.strip()
    detected = (language or "").strip().lower() or detect_language(content)
    if detected:
        metadata["language"] = detected
    if translation and translation.strip():
        metadata["translation"] = translation.strip()
    job = await db.create_job(content, metadata=metadata)
    view = job_view(job)
    master = await db.get_master_resume() if track else None
    if master is not None:
        try:
            card = await db.create_application(
                job_id=job["job_id"],
                resume_id=master["resume_id"],
                master_resume_id=master["resume_id"],
                status="saved",
                company=job.get("company"),
                role=job.get("role"),
            )
            view["application_id"] = card["application_id"]
        except Exception as e:  # noqa: BLE001 - the tracker never blocks saving a job
            logger.warning("Failed to add the job to the tracker: %s", e)
    return view
