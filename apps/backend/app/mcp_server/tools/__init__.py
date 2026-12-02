"""MCP tools, one per module. The calling agent writes content; these store, check and render it."""

from collections.abc import Awaitable, Callable
from typing import Any

from mcp.types import ToolAnnotations

from app.mcp_server.tools.add_application_event import add_application_event
from app.mcp_server.tools.add_career_document import add_career_document
from app.mcp_server.tools.add_job import add_job
from app.mcp_server.tools.complete_agent_task import complete_agent_task
from app.mcp_server.tools.create_application import create_application
from app.mcp_server.tools.create_master_resume import create_master_resume
from app.mcp_server.tools.export_resume_pdf import export_resume_pdf
from app.mcp_server.tools.extract_document_text import extract_document_text
from app.mcp_server.tools.fetch_job_posting import fetch_job_posting
from app.mcp_server.tools.get_agent_task import get_agent_task
from app.mcp_server.tools.get_answers import get_answers
from app.mcp_server.tools.get_application import get_application
from app.mcp_server.tools.get_career_file import get_career_file
from app.mcp_server.tools.get_country_guide import get_country_guide
from app.mcp_server.tools.get_insights import get_insights
from app.mcp_server.tools.get_job import get_job
from app.mcp_server.tools.get_job_fit import get_job_fit
from app.mcp_server.tools.get_resume import get_resume
from app.mcp_server.tools.get_resume_job import get_resume_job
from app.mcp_server.tools.get_resume_schema import get_resume_schema
from app.mcp_server.tools.get_status import get_status
from app.mcp_server.tools.list_applications import list_applications
from app.mcp_server.tools.list_resumes import list_resumes
from app.mcp_server.tools.parse_check_file import parse_check_file
from app.mcp_server.tools.parse_check_resume import parse_check_resume
from app.mcp_server.tools.recalculate_ats_score import recalculate_ats_score
from app.mcp_server.tools.save_answers import save_answers
from app.mcp_server.tools.save_career_questions import save_career_questions
from app.mcp_server.tools.save_tailored_resume import save_tailored_resume
from app.mcp_server.tools.score_resume import score_resume
from app.mcp_server.tools.set_cover_letter import set_cover_letter
from app.mcp_server.tools.set_default_master import set_default_master
from app.mcp_server.tools.set_interview_prep import set_interview_prep
from app.mcp_server.tools.set_job_fit import set_job_fit
from app.mcp_server.tools.set_job_keywords import set_job_keywords
from app.mcp_server.tools.set_job_translation import set_job_translation
from app.mcp_server.tools.set_outreach_message import set_outreach_message
from app.mcp_server.tools.set_resume_title import set_resume_title
from app.mcp_server.tools.tailor_and_verify import tailor_and_verify
from app.mcp_server.tools.update_application import update_application
from app.mcp_server.tools.update_resume import update_resume
from app.mcp_server.tools.validate_tailored_resume import validate_tailored_resume
from app.mcp_server.tools.verify_resume import verify_resume
from app.mcp_server.tools.wait_for_task import wait_for_task

Tool = Callable[..., Awaitable[dict[str, Any]]]

READ_ONLY_TOOLS: list[Tool] = [
    get_status,
    get_resume_schema,
    list_resumes,
    get_resume,
    get_job,
    get_resume_job,
    extract_document_text,
    validate_tailored_resume,
    score_resume,
    parse_check_file,
    parse_check_resume,
    verify_resume,
    list_applications,
    get_country_guide,
    get_answers,
    get_career_file,
    get_job_fit,
    get_application,
    get_insights,
]

# Read a page on the public web; nothing is stored.
WEB_TOOLS: list[Tool] = [fetch_job_posting]

# Create new records, or refresh a value that can be recomputed.
ADDITIVE_TOOLS: list[Tool] = [
    create_master_resume,
    add_job,
    save_tailored_resume,
    tailor_and_verify,
    recalculate_ats_score,
    create_application,
    add_career_document,
    add_application_event,
    # Taking a task the app queued, and reporting on it.
    wait_for_task,
    complete_agent_task,
    get_agent_task,
]

# Replace stored content or settings, or overwrite an existing file.
DESTRUCTIVE_TOOLS: list[Tool] = [
    update_resume,
    set_resume_title,
    set_cover_letter,
    set_outreach_message,
    set_default_master,
    set_job_keywords,
    set_job_fit,
    export_resume_pdf,
    update_application,
    save_answers,
    save_career_questions,
    set_job_translation,
    set_interview_prep,
]

READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=False)
WEB = ToolAnnotations(read_only_hint=True, open_world_hint=True)
ADDITIVE = ToolAnnotations(
    read_only_hint=False, destructive_hint=False, open_world_hint=False
)
DESTRUCTIVE = ToolAnnotations(
    read_only_hint=False, destructive_hint=True, open_world_hint=False
)
