from typing import Annotated, Any

from pydantic import Field

from app.mcp_server.tools._shared import guard
from app.services import agent_tasks


@guard
async def wait_for_task(
    timeout_seconds: Annotated[int, Field(ge=0, le=86400)] = 1800,
) -> dict[str, Any]:
    """Wait for work the app hands to you, take the first task, and return it with its instructions.

    The user works in the app; when something there needs you (a master CV was
    uploaded, a job posting was saved), it becomes a task. This returns as soon as
    one is waiting, or with task null after timeout_seconds. While it waits, the app shows the user that
    their agent is there. Call it with timeout_seconds=0 when the skill is loaded,
    to pick up anything handed over while no session was open. To keep listening
    while the user works in the app, run it as a background command if your
    harness has them and start it again after each task; over MCP keep
    timeout_seconds at 50 or less and call it again. A task you take is yours: do
    what instructions says, then report with complete_agent_task. For a long task
    instructions is a hand-over: it names get_agent_task, which returns the steps
    to whoever does the work, so you never copy them to a sub-agent yourself.
    """
    task = await agent_tasks.wait_for_task(timeout_seconds)
    if task is None:
        return {"task": None, "instructions": None}
    return {"task": task, "instructions": await agent_tasks.instructions(task)}
