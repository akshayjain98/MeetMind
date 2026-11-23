import uuid
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, str_enum
from app.models.enums import DocumentStatus

if TYPE_CHECKING:
    from app.models.knowledge import ProjectKnowledge
    from app.models.project import Project


class ProjectDocument(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """An uploaded file. Bytes live on the local filesystem; only metadata lives here."""

    __tablename__ = "project_documents"
    __table_args__ = (
        UniqueConstraint("project_id", "sha256"),  # same file uploaded twice -> reject
        CheckConstraint("size_bytes > 0", name="size_bytes_positive"),
        CheckConstraint("chunk_count >= 0", name="chunk_count_non_negative"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    original_filename: Mapped[str] = mapped_column(String(255))  # display only, never a path
    stored_path: Mapped[str] = mapped_column(String(1024), unique=True)  # relative to data_dir
    content_type: Mapped[str] = mapped_column(String(127))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64))
    status: Mapped[DocumentStatus] = mapped_column(
        str_enum(DocumentStatus, "document_status"),
        default=DocumentStatus.UPLOADED,
        server_default=DocumentStatus.UPLOADED.value,
    )
    error_message: Mapped[str | None] = mapped_column(Text)
    chunk_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")

    project: Mapped["Project"] = relationship(back_populates="documents")
    chunks: Mapped[list["ProjectKnowledge"]] = relationship(
        back_populates="document", cascade="all, delete-orphan", passive_deletes=True
    )
