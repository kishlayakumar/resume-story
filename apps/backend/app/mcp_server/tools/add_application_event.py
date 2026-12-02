from typing import Any, Literal

from mcp.server.mcpserver.exceptions import ToolError

from app.database import db
from app.mcp_server.tools._shared import guard
from app.schemas.applications import MAX_EVENT_CHARACTERS
from app.services.reply_signals import ReplySignal, classify_reply


@guard
async def add_application_event(
    application_id: str,
    body: str,
    kind: Literal["auto", "note", "reply"] = "auto",
) -> dict[str, Any]:
    """Add a note to a tracker card, or record a reply from the employer and let the card move.

    Paste the employer's message as body. A reply that clearly rejects, invites to
    an interview, makes an offer or asks a question moves the card to that column
    (moved is true); one that only hints returns suggested_status and leaves the
    card where it is. Use kind "note" for the user's own notes. To move a card
    yourself, call update_application.
    """
    text = body.strip()
    if not text or len(text) > MAX_EVENT_CHARACTERS:
        raise ToolError(f"body must be 1-{MAX_EVENT_CHARACTERS} characters.")
    application = await db.get_application(application_id)
    if not application:
        raise ToolError(f"Application not found: {application_id}")
    previous = application["status"]
    reading = ReplySignal() if kind == "note" else classify_reply(text, previous)
    event = await db.add_application_event(
        application_id,
        kind="reply" if kind == "reply" or reading.signal else "note",
        body=text,
        signal=reading.signal,
        evidence=reading.evidence,
    )
    moved = bool(reading.confident and reading.status)
    if moved:
        updates: dict[str, Any] = {"status": reading.status}
        if reading.signal == "rejection":
            if not application.get("rejection_stage"):
                updates["rejection_stage"] = reading.rejection_stage
            if not application.get("rejection_reason"):
                updates["rejection_reason"] = reading.evidence
        application = (
            await db.update_application(application_id, updates) or application
        )
    return {
        "event": event,
        "application": application,
        "moved": moved,
        "previous_status": previous if moved else None,
        "signal": reading.signal,
        "suggested_status": None if moved else reading.status,
        "evidence": reading.evidence,
    }
