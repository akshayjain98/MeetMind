from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import CheckConstraint, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import (
    EMPTY_JSON_LIST,
    EMPTY_JSON_OBJECT,
    Base,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)

if TYPE_CHECKING:
    from app.models.project import Project


class UserProfile(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """The single local user's professional profile. Also the authorization principal."""

    __tablename__ = "user_profiles"
    __table_args__ = (
        CheckConstraint("years_of_experience >= 0", name="years_of_experience_non_negative"),
        CheckConstraint("username = lower(username)", name="username_lowercase"),
    )

    # Login credentials for the single local account. username is stored lowercase.
    username: Mapped[str] = mapped_column(String(64), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    full_name: Mapped[str] = mapped_column(String(200))
    headline: Mapped[str | None] = mapped_column(String(300))
    summary: Mapped[str | None] = mapped_column(Text)
    years_of_experience: Mapped[Decimal | None] = mapped_column(Numeric(4, 1))
    # [{"company", "title", "start", "end", "highlights": [str]}]
    experience: Mapped[list[dict[str, Any]]] = mapped_column(
        default=list, server_default=EMPTY_JSON_LIST
    )
    # [{"name", "level", "years"}]
    technical_skills: Mapped[list[dict[str, Any]]] = mapped_column(
        default=list, server_default=EMPTY_JSON_LIST
    )
    responsibilities: Mapped[list[str]] = mapped_column(
        default=list, server_default=EMPTY_JSON_LIST
    )
    # {"tone", "answer_length", "language", "avoid": [str], ...}
    communication_style: Mapped[dict[str, Any]] = mapped_column(
        default=dict, server_default=EMPTY_JSON_OBJECT
    )
    # How the live copilot behaves: {"answer_speed", "answer_style", "mini_text_size", ...}.
    # Validated by app.schemas.settings.CopilotSettings; missing keys take its defaults.
    copilot_settings: Mapped[dict[str, Any]] = mapped_column(
        default=dict, server_default=EMPTY_JSON_OBJECT
    )

    projects: Mapped[list["Project"]] = relationship(
        back_populates="profile", cascade="all, delete-orphan", passive_deletes=True
    )
