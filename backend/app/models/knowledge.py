import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from pgvector.sqlalchemy import VECTOR
from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import EMPTY_JSON_OBJECT, Base, TimestampMixin, UUIDPrimaryKeyMixin, str_enum
from app.models.enums import KnowledgeSourceType

if TYPE_CHECKING:
    from app.models.document import ProjectDocument
    from app.models.project import Project


class ProjectKnowledge(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A retrievable text chunk and its embedding (pgvector), stored together in one row.

    The vector column is dimensionless because the dimension depends on the configured embedding
    model; ``embedding_model`` says which model produced it, and every search filters on it, so
    vectors from different models are never compared."""

    __tablename__ = "project_knowledge"
    __table_args__ = (
        CheckConstraint(
            "(source_type = 'document') = (document_id IS NOT NULL)",
            name="document_id_matches_source_type",
        ),
        CheckConstraint("chunk_index >= 0", name="chunk_index_non_negative"),
        CheckConstraint(
            "(embedding IS NULL) = (embedding_model IS NULL)",
            name="embedding_matches_model",
        ),
        Index(
            "uq_project_knowledge_document_chunk",
            "document_id",
            "chunk_index",
            unique=True,
            postgresql_where=text("document_id IS NOT NULL"),
        ),
        Index(
            "uq_project_knowledge_field_chunk",
            "project_id",
            "source_ref",
            "chunk_index",
            unique=True,
            postgresql_where=text("source_type = 'project_field'"),
        ),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    document_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("project_documents.id", ondelete="CASCADE")
    )
    source_type: Mapped[KnowledgeSourceType] = mapped_column(
        str_enum(KnowledgeSourceType, "knowledge_source_type")
    )
    # project_field -> field name (e.g. "architecture"); document -> page/section label
    source_ref: Mapped[str | None] = mapped_column(String(255))
    chunk_index: Mapped[int] = mapped_column(Integer)
    content: Mapped[str] = mapped_column(Text)
    content_sha256: Mapped[str] = mapped_column(String(64))
    token_count: Mapped[int | None] = mapped_column(Integer)
    # NULL until embedded; a model change means re-embed rows whose model differs.
    # Deferred: ordinary loads of chunks never pull the vector.
    embedding: Mapped[list[float] | None] = mapped_column(VECTOR(), deferred=True)
    embedding_model: Mapped[str | None] = mapped_column(String(128))
    embedded_at: Mapped[datetime | None] = mapped_column()
    # Python attribute can't be "metadata" (reserved by SQLAlchemy declarative).
    extra: Mapped[dict[str, Any]] = mapped_column(
        "metadata", default=dict, server_default=EMPTY_JSON_OBJECT
    )

    project: Mapped["Project"] = relationship(back_populates="knowledge")
    document: Mapped["ProjectDocument | None"] = relationship(back_populates="chunks")
