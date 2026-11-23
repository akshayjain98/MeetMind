import uuid
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, CreatedAtMixin, UUIDPrimaryKeyMixin, str_enum
from app.models.enums import AudioSource, SpeakerRole

if TYPE_CHECKING:
    from app.models.meeting import Meeting


class TranscriptSegment(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """A FINAL transcript segment. Partials are streamed to the client but never persisted.
    Immutable once written, hence no updated_at."""

    __tablename__ = "transcript_segments"
    __table_args__ = (
        UniqueConstraint("meeting_id", "sequence"),
        CheckConstraint("start_ms >= 0 AND end_ms >= start_ms", name="valid_time_range"),
        CheckConstraint(
            "confidence IS NULL OR (confidence >= 0 AND confidence <= 1)", name="confidence_range"
        ),
        Index("ix_transcript_segments_meeting_id_start_ms", "meeting_id", "start_ms"),
    )

    meeting_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("meetings.id", ondelete="CASCADE"))
    source: Mapped[AudioSource] = mapped_column(str_enum(AudioSource, "audio_source"))
    speaker_role: Mapped[SpeakerRole] = mapped_column(str_enum(SpeakerRole, "speaker_role"))
    sequence: Mapped[int] = mapped_column(Integer)  # monotonic per meeting, across sources
    start_ms: Mapped[int] = mapped_column(Integer)  # offset from meeting.started_at
    end_ms: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    confidence: Mapped[float | None] = mapped_column(Float)
    language: Mapped[str | None] = mapped_column(String(16))

    meeting: Mapped["Meeting"] = relationship(back_populates="segments")
