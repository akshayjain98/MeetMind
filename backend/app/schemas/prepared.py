import uuid
from datetime import datetime
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.models import PreparedOrigin, PreparedStatus

Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]
AnswerText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=4_000)]


class PreparedAnswerRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    question: str
    answer_text: str
    missing_information: list[str]
    evidence: list[dict[str, Any]]
    status: PreparedStatus
    origin: PreparedOrigin
    edited: bool
    error_message: str | None
    created_at: datetime
    updated_at: datetime


class PrepState(BaseModel):
    """A project's prepared answers, and whether new questions are being suggested."""

    suggesting: bool
    suggest_error: str | None
    items: list[PreparedAnswerRead]


class SuggestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    count: int = Field(default=15, ge=1, le=30)


class PreparedCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: Question


class PreparedUpdate(BaseModel):
    """Full replacement. A blank answer means "write one for me"."""

    model_config = ConfigDict(extra="forbid")

    question: Question
    answer_text: AnswerText = ""
