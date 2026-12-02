from typing import Any

from app.database import db
from app.mcp_server.tools._shared import guard
from app.services.insights import build_insights


@guard
async def get_insights() -> dict[str, Any]:
    """What the user's applications so far say: reply rate, the stage most rejections happen at (focus), requirements several postings ask for that the master resume does not show (top_gaps), applications waiting for a reply, and lessons noted on rejected ones.

    Read it before tailoring a new application, and use it: ask about a repeated
    gap, and apply the lessons.
    """
    return (await build_insights(db)).model_dump()
