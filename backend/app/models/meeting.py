import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import CheckConstraint, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import EMPTY_JSON_OBJECT, Base, TimestampMixin, UUIDPrimaryKeyMixin, str_enum
from app.models.enums import MeetingStatus

if TYPE_CHECKING:
    from app.models.answer import AIAnswer
    from app.models.project import Project
    from app.models.transcript import TranscriptSegment


class Meeting(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One live copilot session against one selected project.

    Ownership is derived via project -> profile (no denormalized profile_id to drift)."""

    __tablename__ = "meetings"
    __table_args__ = (
        CheckConstraint(
            "ended_at IS NULL OR (started_at IS NOT NULL AND ended_at >= started_at)",
            name="ended_after_started",
        ),
        Index("ix_meetings_project_id_created_at", "project_id", "created_at"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    title: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[MeetingStatus] = mapped_column(
        str_enum(MeetingStatus, "meeting_status"),
        default=MeetingStatus.CREATED,
        server_default=MeetingStatus.CREATED.value,
    )
    started_at: Mapped[datetime | None] = mapped_column()
    ended_at: Mapped[datetime | None] = mapped_column()
    # Snapshot of provider/model/language choices for this session (reproducibility).
    settings: Mapped[dict[str, Any]] = mapped_column(default=dict, server_default=EMPTY_JSON_OBJECT)

    project: Mapped["Project"] = relationship(back_populates="meetings")
    segments: Mapped[list["TranscriptSegment"]] = relationship(
        back_populates="meeting",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="TranscriptSegment.sequence",
    )
    answers: Mapped[list["AIAnswer"]] = relationship(
        back_populates="meeting",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="AIAnswer.created_at",
    )
