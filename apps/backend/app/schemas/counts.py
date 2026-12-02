"""Counts shared by the answers and tracker schemas."""

from pydantic import BaseModel


class AnswerCounts(BaseModel):
    """How many answers are in each state."""

    total: int = 0
    ready: int = 0
    draft: int = 0
    needs_input: int = 0
