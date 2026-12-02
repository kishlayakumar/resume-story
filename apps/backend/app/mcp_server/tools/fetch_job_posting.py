from typing import Any

from mcp.server.mcpserver.exceptions import ToolError

from app.mcp_server.tools._shared import guard
from app.services.job_fetch import JobFetchError
from app.services.job_fetch import fetch_job_posting as read_posting


@guard
async def fetch_job_posting(url: str) -> dict[str, Any]:
    """Read a job posting from its public web page: content, role, company, location, country and language.

    Nothing is stored: pass the result to add_job with source_url. Pages behind a
    login, and boards that block automated readers, fail; then ask the user to
    paste the text.
    """
    try:
        return (await read_posting(url)).model_dump()
    except JobFetchError as e:
        raise ToolError(str(e)) from e
