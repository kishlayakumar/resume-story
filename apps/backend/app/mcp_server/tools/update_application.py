from typing import Annotated, Any

from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field
from pydantic.json_schema import JsonSchemaValue, SkipJsonSchema
from pydantic_core import core_schema

from app.database import db
from app.mcp_server.tools._shared import guard
from app.schemas.applications import ApplicationStatus, RejectionStage
from app.services.reply_signals import rejection_stage_for


class _Unset:
    """Default for an omitted argument, so omitted differs from an explicit null."""

    @classmethod
    def __get_pydantic_core_schema__(
        cls, _source: Any, _handler: Any
    ) -> core_schema.CoreSchema:
        return core_schema.is_instance_schema(
            cls,
            serialization=core_schema.plain_serializer_function_ser_schema(
                lambda _value: None
            ),
        )


UNSET = _Unset()


def _hide_default(schema: JsonSchemaValue) -> None:
    schema.pop("default", None)


_omittable = Field(json_schema_extra=_hide_default)
StatusArg = Annotated[ApplicationStatus | SkipJsonSchema[_Unset], _omittable]
PositionArg = Annotated[int | None | SkipJsonSchema[_Unset], _omittable]
TextArg = Annotated[str | None | SkipJsonSchema[_Unset], _omittable]
StageArg = Annotated[RejectionStage | None | SkipJsonSchema[_Unset], _omittable]


@guard
async def update_application(
    application_id: str,
    status: StatusArg = UNSET,
    position: PositionArg = UNSET,
    notes: TextArg = UNSET,
    company: TextArg = UNSET,
    role: TextArg = UNSET,
    rejection_stage: StageArg = UNSET,
    rejection_reason: TextArg = UNSET,
    lessons: TextArg = UNSET,
) -> dict[str, Any]:
    """Move or edit a tracker card. Omitted fields stay unchanged. Pass null for notes, company or role to clear it, or for position to move the card to the end of its column.

    For a rejected application: rejection_stage is where it ended (resume: no person
    answered; screen: after a recruiter's first contact; interview; offer),
    rejection_reason is what the employer said, and lessons is what to change next
    time, written with the user. get_insights reads these back before the next job.
    """
    updates: dict[str, Any] = {
        key: value
        for key, value in (
            ("position", position),
            ("notes", notes),
            ("company", company),
            ("role", role),
            ("rejection_stage", rejection_stage),
            ("rejection_reason", rejection_reason),
            ("lessons", lessons),
        )
        if value is not UNSET
    }
    if isinstance(status, ApplicationStatus):
        updates["status"] = status.value
    if not updates:
        raise ToolError("Nothing to update.")
    if updates.get("status") == "rejected" and "rejection_stage" not in updates:
        current = await db.get_application(application_id)
        if current and current["status"] != "rejected":
            if not current.get("rejection_stage"):
                updates["rejection_stage"] = rejection_stage_for(current["status"])
    updated = await db.update_application(application_id, updates)
    if not updated:
        raise ToolError(f"Application not found: {application_id}")
    return updated
