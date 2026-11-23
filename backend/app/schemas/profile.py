import uuid
from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from app.schemas.fields import (
    MediumText,
    OptionalLongText,
    OptionalMediumText,
    OptionalShortText,
    OptionalYearMonth,
    ShortText,
)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ExperienceEntry(_Strict):
    company: ShortText
    title: ShortText
    start: OptionalYearMonth = Field(default=None, description="YYYY-MM")
    end: OptionalYearMonth = Field(default=None, description="YYYY-MM; null means present")
    highlights: list[MediumText] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def _end_after_start(self) -> Self:
        # Zero-padded YYYY-MM strings compare correctly as strings.
        if self.start and self.end and self.end < self.start:
            raise ValueError("end must not be before start")
        return self


SkillLevel = Literal["beginner", "intermediate", "advanced", "expert"]


class Skill(_Strict):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    level: SkillLevel | None = None
    years: float | None = Field(default=None, ge=0, le=60)


class CommunicationStyle(_Strict):
    """How suggested answers should sound. Consumed by answer generation (Milestone 8)."""

    tone: Literal["conversational", "professional", "technical"] = "conversational"
    answer_length: Literal["brief", "standard", "detailed"] = "brief"
    language: Annotated[str, StringConstraints(pattern=r"^[a-z]{2,3}(-[A-Z]{2})?$")] = "en"
    notes: OptionalMediumText = Field(
        default=None, description="Free-form guidance, e.g. 'avoid buzzwords'."
    )


class ProfileFields(_Strict):
    full_name: ShortText
    headline: OptionalShortText = None
    summary: OptionalLongText = None
    years_of_experience: float | None = Field(default=None, ge=0, le=80)
    experience: list[ExperienceEntry] = Field(default_factory=list, max_length=30)
    technical_skills: list[Skill] = Field(default_factory=list, max_length=100)
    responsibilities: list[MediumText] = Field(default_factory=list, max_length=50)
    communication_style: CommunicationStyle = Field(default_factory=CommunicationStyle)

    @field_validator("technical_skills")
    @classmethod
    def _unique_skills(cls, skills: list[Skill]) -> list[Skill]:
        seen: set[str] = set()
        for skill in skills:
            key = skill.name.casefold()
            if key in seen:
                raise ValueError(f"duplicate skill: {skill.name}")
            seen.add(key)
        return skills


class ProfileUpdate(ProfileFields):
    """Full replacement of the editable profile (PUT semantics). Credentials aren't editable."""


class ProfileRead(ProfileFields):
    model_config = ConfigDict(from_attributes=True, extra="ignore")

    id: uuid.UUID
    username: str
    created_at: datetime
    updated_at: datetime
