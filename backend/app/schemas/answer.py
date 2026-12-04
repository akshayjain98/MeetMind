import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict

from app.models import AnswerOrigin, AnswerStatus, MeetingStatus


class AnswerRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    meeting_id: uuid.UUID
    question_text: str
    answer_text: str
    status: AnswerStatus
    origin: AnswerOrigin
    missing_information: list[str]
    evidence: list[dict[str, Any]]
    parent_answer_id: uuid.UUID | None
    prepared_answer_id: uuid.UUID | None
    trigger_segment_id: uuid.UUID | None
    llm_model: str | None
    first_token_ms: int | None
    total_ms: int | None
    speech_to_first_token_ms: int | None
    error_message: str | None
    created_at: datetime
    completed_at: datetime | None


class MeetingSummary(BaseModel):
    id: uuid.UUID
    title: str | None
    status: MeetingStatus
    project_id: uuid.UUID
    project_name: str
    started_at: datetime | None
    ended_at: datetime | None
    created_at: datetime
    answer_count: int
    segment_count: int
