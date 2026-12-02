from typing import Any

from mcp.server.mcpserver.exceptions import ToolError

from app.mcp_server.tools._shared import guard
from app.services import agent_tasks


@guard
async def complete_agent_task(
    task_id: str, summary: str = "", error: str = ""
) -> dict[str, Any]:
    """Report what you did with a task from wait_for_task. The app shows it to the user.

    summary is a few short lines of plain text in the user's language: what you
    did and anything they should look at. If the task could not be done, pass
    error with the reason in one sentence instead. Write nothing here that the
    user did not ask to keep: it is a report, not a place for data.
    """
    if not summary.strip() and not error.strip():
        raise ToolError(
            "Pass a summary of what you did, or the error that stopped you."
        )
    task = await agent_tasks.complete(task_id, summary=summary, error=error)
    if task is None:
        raise ToolError(
            "That task is not running: it was already reported, or it is not yours."
        )
    return {"task": task}
