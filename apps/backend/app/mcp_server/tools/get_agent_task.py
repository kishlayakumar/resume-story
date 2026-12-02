from typing import Any

from mcp.server.mcpserver.exceptions import ToolError

from app.database import db
from app.mcp_server.tools._shared import guard
from app.services import agent_tasks


@guard
async def get_agent_task(task_id: str) -> dict[str, Any]:
    """One task from the app's queue, with every step of it.

    wait_for_task hands a long task (a whole job application) over without its
    steps, so that they are not copied from one agent to the next. Whoever does
    the work calls this with the task's id and follows instructions from start to
    end; they finish with the report to the app. instructions is null when the
    task is no longer running: it was reported already, and there is nothing to do.
    """
    task = await db.get_agent_task(task_id)
    if task is None:
        raise ToolError(f"Task not found: {task_id}")
    if task["status"] != "running":
        return {"task": task, "instructions": None}
    return {"task": task, "instructions": await agent_tasks.worker_instructions(task)}
