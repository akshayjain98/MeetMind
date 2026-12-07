import uuid
from typing import TYPE_CHECKING, Any

from pgvector.sqlalchemy import VECTOR
from sqlalchemy import Boolean, ForeignKey, Index, String, Text, false
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import EMPTY_JSON_LIST, Base, TimestampMixin, UUIDPrimaryKeyMixin, str_enum
from app.models.enums import PreparedOrigin, PreparedStatus

if TYPE_CHECKING:
    from app.models.project import Project


class PreparedAnswer(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """An answer written before the interview, served instantly when the question comes up.

    The question's embedding is what live questions are matched against. As with project
    knowledge, ``embedding_model`` says which model produced it and matching filters on it.
    """

    __tablename__ = "prepared_answers"
    __table_args__ = (
        Index("ix_prepared_answers_project_id_created_at", "project_id", "created_at"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    question: Mapped[str] = mapped_column(Text)
    answer_text: Mapped[str] = mapped_column(Text, default="", server_default="")
    missing_information: Mapped[list[str]] = mapped_column(
        default=list, server_default=EMPTY_JSON_LIST
    )
    evidence: Mapped[list[dict[str, Any]]] = mapped_column(
        default=list, server_default=EMPTY_JSON_LIST
    )
    status: Mapped[PreparedStatus] = mapped_column(
        str_enum(PreparedStatus, "prepared_status"),
        default=PreparedStatus.PENDING,
        server_default=PreparedStatus.PENDING.value,
    )
    origin: Mapped[PreparedOrigin] = mapped_column(str_enum(PreparedOrigin, "prepared_origin"))
    # The user rewrote the answer: never overwrite it with a generated one.
    edited: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    # The answer style (CopilotSettings.answer_style) the text was written in. Null: unknown
    # (written before styles existed). A generated answer in another style than the user's is
    # rewritten, and not served meanwhile; one the user edited is theirs and always served.
    answer_style: Mapped[str | None] = mapped_column(String(16))
    error_message: Mapped[str | None] = mapped_column(Text)
    embedding: Mapped[list[float] | None] = mapped_column(VECTOR(), deferred=True)
    embedding_model: Mapped[str | None] = mapped_column(String(128))

    project: Mapped["Project"] = relationship(back_populates="prepared_answers")
