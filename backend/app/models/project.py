import uuid
from typing import TYPE_CHECKING, Any

from sqlalchemy import ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import EMPTY_JSON_LIST, Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.document import ProjectDocument
    from app.models.knowledge import ProjectKnowledge
    from app.models.meeting import Meeting
    from app.models.prepared import PreparedAnswer
    from app.models.profile import UserProfile


class Project(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "projects"
    __table_args__ = (UniqueConstraint("profile_id", "name"),)

    profile_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("user_profiles.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(200))
    overview: Mapped[str | None] = mapped_column(Text)
    country: Mapped[str | None] = mapped_column(String(100))
    role: Mapped[str | None] = mapped_column(String(200))
    technologies: Mapped[list[str]] = mapped_column(default=list, server_default=EMPTY_JSON_LIST)
    architecture: Mapped[str | None] = mapped_column(Text)
    # [{"name", "description"}]
    features: Mapped[list[dict[str, Any]]] = mapped_column(
        default=list, server_default=EMPTY_JSON_LIST
    )
    contribution: Mapped[str | None] = mapped_column(Text)
    # [{"challenge", "solution", "outcome"}]
    challenges: Mapped[list[dict[str, Any]]] = mapped_column(
        default=list, server_default=EMPTY_JSON_LIST
    )
    implementation_details: Mapped[str | None] = mapped_column(Text)

    profile: Mapped["UserProfile"] = relationship(back_populates="projects")
    documents: Mapped[list["ProjectDocument"]] = relationship(
        back_populates="project", cascade="all, delete-orphan", passive_deletes=True
    )
    knowledge: Mapped[list["ProjectKnowledge"]] = relationship(
        back_populates="project", cascade="all, delete-orphan", passive_deletes=True
    )
    meetings: Mapped[list["Meeting"]] = relationship(
        back_populates="project", cascade="all, delete-orphan", passive_deletes=True
    )
    prepared_answers: Mapped[list["PreparedAnswer"]] = relationship(
        back_populates="project", cascade="all, delete-orphan", passive_deletes=True
    )
