"""Resume Story MCP server over stdio. The calling agent is the LLM."""

import logging
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from mcp.server import MCPServer

from app import __version__
from app.config import migrate_legacy_keys, settings
from app.database import db
from app.mcp_server import tools
from app.pdf import close_pdf_renderer
from app.scripts.migrate_tinydb_to_sqlite import migrate

logger = logging.getLogger(__name__)

INSTRUCTIONS = """\
This app is a deterministic store, checker and renderer for a job search. You are \
the LLM: you write the content, these tools store, check and render it. Nothing \
here deletes a resume or job, but update_resume, set_resume_title, \
set_cover_letter, set_outreach_message, set_interview_prep, set_default_master, \
set_job_keywords, set_job_fit, set_job_translation, save_answers, \
save_career_questions and \
update_application overwrite what is stored, and \
export_resume_pdf overwrites any existing file at its output path. Check what is there before you pick a target; \
tailor_and_verify and save_tailored_resume add new versions without overwriting.

The user works in the web app, and the app hands you work through a queue: call \
wait_for_task (timeout_seconds=0 to look once) before anything else, do what a task's \
instructions say, and report with complete_agent_task. A long task (a whole job \
application) is handed over without its steps: whoever does the work reads them with \
get_agent_task.

Typical flow:
1. get_status, then list_resumes / get_resume. To import a file: \
extract_document_text -> get_resume_schema -> create_master_resume. An install \
keeps max_master_resumes masters (one by default): when one exists, change it \
with update_resume and do not create another.
2. Fill the career file: add_career_document for every old resume, cover letter \
and posting the user has, then save_career_questions to ask what the documents \
leave unsaid (results, numbers, scope, tools, security work, projects). \
get_career_file returns it all. Write answered questions into the master with \
update_resume, in the user's words, then mark them merged.
3. add_job with the job description (any language; fetch_job_posting reads one \
from a link), its role (the posting's job title, which title match is scored \
on), the country the user is applying in and the keywords you extracted. For a \
posting that is not in English, pass its English translation too. The job gets \
a tracker card in Saved. The result's country_guide says what a recruiter there \
expects; get_country_guide returns it for any country.
4. Judge the fit: read each thing the posting asks for against the master CV \
and save your verdicts with set_job_fit (shown, partly or missing, with the line \
of the CV that shows it). get_job_fit alone is a word match and reads low for a \
CV that says the same in other words. Tell the user the percentage, what is \
strong and where the gaps are, and ask about each gap before you tailor. \
get_insights adds what earlier applications taught.
5. Write tailored resume_data from the source resume: two pages, cut for this \
job. Keep what shows how the user would add value to this employer and leave \
the rest out (bullets, projects, items, list entries; a section is hidden with \
isVisible false). Keep personalInfo, titles, employers and dates, and every \
role and degree; never invent metrics or skills. Follow the country_guide for \
language and personal details.
6. tailor_and_verify with the source, job, resume_data, cut=true and \
print_settings. It validates, saves, renders once, parse-checks and scores, and \
moves the job's card to Applied (applied=false leaves it in Saved). If saved is \
false, fix the violations and call it again. The page cap is two pages.
7. For each code in issues, edit with update_resume, then verify_resume. On \
multi_column or low_order_fidelity, suggest a single-column template. On \
weak_writing, rewrite the lines in writing.findings (no em dashes, no weak \
openers, every fact of the line kept, nothing added). PDF \
rendering needs the web frontend running. recalculate_ats_score refreshes the \
score the builder shows after edits.
8. set_cover_letter, then get_answers for the user's reusable answers and \
save_answers with the application's answers to the recruiter's questions, \
quoted the way the country_guide says. Ask the user for anything marked \
needs_input; never guess it.
9. export_resume_pdf to write the final file.
10. When the employer replies, add_application_event with the message: the \
card moves on its own. For an interview, set_interview_prep. For a rejection, \
update_application with rejection_stage, rejection_reason and lessons.
The single-step tools (validate_tailored_resume, save_tailored_resume, \
score_resume, parse_check_resume) remain available.
"""


@asynccontextmanager
async def lifespan(_server: MCPServer) -> AsyncIterator[None]:
    """Same startup and shutdown steps as the FastAPI app."""
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    await migrate()
    migrate_legacy_keys()
    try:
        yield
    finally:
        try:
            await close_pdf_renderer()
        except Exception as e:
            logger.error("Error closing PDF renderer: %s", e)
        try:
            await db.close()
        except Exception as e:
            logger.error("Error closing database: %s", e)


def build_server() -> MCPServer:
    server = MCPServer(
        "resume-story",
        title="Resume Story",
        instructions=INSTRUCTIONS,
        version=__version__,
        lifespan=lifespan,
    )
    for fn in tools.READ_ONLY_TOOLS:
        server.tool(annotations=tools.READ_ONLY)(fn)
    for fn in tools.WEB_TOOLS:
        server.tool(annotations=tools.WEB)(fn)
    for fn in tools.ADDITIVE_TOOLS:
        server.tool(annotations=tools.ADDITIVE)(fn)
    for fn in tools.DESTRUCTIVE_TOOLS:
        server.tool(annotations=tools.DESTRUCTIVE)(fn)
    return server


def main() -> None:
    # stdout carries the protocol; everything else goes to stderr.
    logging.basicConfig(
        stream=sys.stderr,
        level=getattr(logging, settings.log_level, logging.INFO),
        force=True,
    )
    build_server().run("stdio")


if __name__ == "__main__":
    main()
