import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import EMPTY_JSON_LIST, Base, TimestampMixin, UUIDPrimaryKeyMixin, str_enum
from app.models.enums import AnswerOrigin, AnswerStatus

if TYPE_CHECKING:
    from app.models.meeting import Meeting
    from app.models.transcript import TranscriptSegment


class AIAnswer(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "ai_answers"
    __table_args__ = (
        CheckConstraint("first_token_ms IS NULL OR first_token_ms >= 0", name="first_token_ms_nn"),
        CheckConstraint("total_ms IS NULL OR total_ms >= 0", name="total_ms_nn"),
        CheckConstraint(
            "speech_to_first_token_ms IS NULL OR speech_to_first_token_ms >= 0",
            name="speech_to_first_token_ms_nn",
        ),
        # Duplicate suppression looks up recent answers by normalized question hash.
        Index("ix_ai_answers_meeting_id_question_hash", "meeting_id", "question_hash"),
        Index("ix_ai_answers_meeting_id_created_at", "meeting_id", "created_at"),
    )

    meeting_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("meetings.id", ondelete="CASCADE"))
    trigger_segment_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("transcript_segments.id", ondelete="SET NULL")
    )
    # Set when the question was detected as a follow-up to an earlier answer.
    parent_answer_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("ai_answers.id", ondelete="SET NULL")
    )
    # Set when the answer was served from the interview prep list instead of generated live.
    prepared_answer_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("prepared_answers.id", ondelete="SET NULL")
    )
    origin: Mapped[AnswerOrigin] = mapped_column(
        str_enum(AnswerOrigin, "answer_origin"),
        default=AnswerOrigin.DETECTED,
        server_default=AnswerOrigin.DETECTED.value,
    )
    question_text: Mapped[str] = mapped_column(Text)
    question_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[AnswerStatus] = mapped_column(
        str_enum(AnswerStatus, "answer_status"),
        default=AnswerStatus.STREAMING,
        server_default=AnswerStatus.STREAMING.value,
    )
    answer_text: Mapped[str] = mapped_column(Text, default="", server_default="")
    # Facts the model needed but could not find in profile/project evidence.
    missing_information: Mapped[list[str]] = mapped_column(
        default=list, server_default=EMPTY_JSON_LIST
    )
    # [{"knowledge_id", "score", "source_ref"}] - what grounded this answer.
    evidence: Mapped[list[dict[str, Any]]] = mapped_column(
        default=list, server_default=EMPTY_JSON_LIST
    )
    llm_provider: Mapped[str | None] = mapped_column(String(64))
    llm_model: Mapped[str | None] = mapped_column(String(128))
    first_token_ms: Mapped[int | None] = mapped_column(Integer)
    total_ms: Mapped[int | None] = mapped_column(Integer)
    # What the candidate feels: from the interviewer going quiet (end of the question's last
    # utterance) to the first visible word, across VAD, STT, detection, retrieval and the LLM.
    # first_token_ms only covers the generation step. NULL for answers with no speech trigger.
    speech_to_first_token_ms: Mapped[int | None] = mapped_column(Integer)
    error_message: Mapped[str | None] = mapped_column(Text)
    completed_at: Mapped[datetime | None] = mapped_column()

    meeting: Mapped["Meeting"] = relationship(back_populates="answers")
    trigger_segment: Mapped["TranscriptSegment | None"] = relationship()
    parent_answer: Mapped["AIAnswer | None"] = relationship(remote_side="AIAnswer.id")
