import logging
from typing import Any

from app.mcp_server.tools._shared import (
    country_max_pages,
    default_print_settings,
    ensure_within_size_limit,
    guard,
    require_job,
    require_resume,
    require_structured,
    store_tailored_resume,
    tailoring_report,
)
from app.mcp_server.tools.verify_resume import MaxPages, verify
from app.schemas import ResumeData
from app.schemas.models import PageFitSettings

logger = logging.getLogger(__name__)


@guard
async def tailor_and_verify(
    source_resume_id: str,
    job_id: str,
    resume_data: ResumeData,
    title: str | None = None,
    print_settings: PageFitSettings | None = None,
    max_pages: MaxPages = None,
    track_application: bool = True,
    applied: bool = True,
    cut: bool = False,
) -> dict[str, Any]:
    """Validate, save and verify a tailored resume you wrote, in one call.

    If validation fails nothing is written and saved is false. Otherwise the resume is saved,
    the job's tracker card takes it and moves from Saved to Applied, and the result includes
    the same report as verify_resume. Pass applied=false to leave the card in Saved: the
    resume is written before the user has decided to send it, and they mark it applied
    themselves. Without print_settings and max_pages, the paper size of the job's country
    applies and the page cap is two pages (or the country's limit where that is shorter).
    Pass cut=true when the resume leaves parts of the source out to fit that: bullets,
    whole projects, items of a custom section, skills and other list entries may be left
    out, and a section may be hidden (isVisible false in sectionMeta). Every role and
    degree stays, and what is kept is checked as strictly as without it: a kept bullet is
    a rewrite of one bullet of the source and holds no number that bullet lacks.
    validation.cuts counts what was left out. Without cut, anything missing is refused.
    If verification itself fails
    after the save, the result has saved true and verify_error instead of the report: do not
    save again, call verify_resume. Fix issues with update_resume, then call verify_resume.
    """
    source = await require_resume(source_resume_id)
    job = await require_job(job_id)
    candidate = resume_data.model_dump()
    ensure_within_size_limit(candidate)
    validation = tailoring_report(require_structured(source), candidate, cut=cut)
    if not validation["valid"]:
        return {"saved": False, "validation": validation}
    saved = await store_tailored_resume(
        source, job, candidate, title, track_application, applied
    )
    try:
        tailored = await require_resume(saved["resume_id"])
        report = await verify(
            tailored,
            job_id,
            print_settings or await default_print_settings(tailored, job),
            max_pages if max_pages is not None else country_max_pages(job),
        )
    except Exception as e:  # noqa: BLE001 - the resume is already saved
        logger.error("Verify failed after saving %s: %s", saved["resume_id"], e)
        return {
            "saved": True,
            "resume": saved,
            "validation": validation,
            "verify_error": (
                "Verification failed after the resume was saved. Do not save "
                "again; call verify_resume with the saved resume_id."
            ),
        }
    return {"saved": True, "resume": saved, "validation": validation, **report}
