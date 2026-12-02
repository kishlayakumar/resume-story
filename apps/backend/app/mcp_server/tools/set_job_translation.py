from typing import Any

from mcp.server.mcpserver.exceptions import ToolError

from app.database import db
from app.mcp_server.tools._shared import guard, job_view, require_job


@guard
async def set_job_translation(
    job_id: str, translation: str, language: str | None = None
) -> dict[str, Any]:
    """Store the English version of a job posting written in another language, so the user can read it before deciding to apply.

    language is the ISO 639-1 code of the original ("de", "ja"). Keep every
    requirement, number, name and place; keep the headings and lists.
    """
    await require_job(job_id)
    text = translation.strip()
    if not text:
        raise ToolError("translation must not be empty.")
    updates: dict[str, Any] = {"translation": text}
    if language and language.strip():
        updates["language"] = language.strip().lower()
    return job_view(await db.update_job(job_id, updates))
