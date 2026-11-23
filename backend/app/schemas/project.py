import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.fields import (
    OptionalLongText,
    OptionalMediumText,
    OptionalShortText,
    ShortText,
    Tag,
    dedupe_casefold,
)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Feature(_Strict):
    name: ShortText
    description: OptionalMediumText = None


class Challenge(_Strict):
    challenge: ShortText
    solution: OptionalMediumText = None
    outcome: OptionalMediumText = None


class ProjectFields(_Strict):
    name: ShortText
    overview: OptionalLongText = None
    country: OptionalShortText = Field(default=None, description="Where the project was delivered")
    role: OptionalShortText = Field(default=None, description="Your role on the project")
    technologies: list[Tag] = Field(default_factory=list, max_length=100)
    architecture: OptionalLongText = None
    features: list[Feature] = Field(default_factory=list, max_length=50)
    contribution: OptionalLongText = Field(default=None, description="What you personally did")
    challenges: list[Challenge] = Field(default_factory=list, max_length=30)
    implementation_details: OptionalLongText = None

    @field_validator("technologies")
    @classmethod
    def _dedupe_technologies(cls, values: list[str]) -> list[str]:
        return dedupe_casefold(values)


class ProjectCreate(ProjectFields):
    pass


class ProjectUpdate(ProjectFields):
    """Full replacement (PUT semantics)."""


class ProjectRead(ProjectFields):
    model_config = ConfigDict(from_attributes=True, extra="ignore")

    id: uuid.UUID
    created_at: datetime
    updated_at: datetime


class ProjectSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    role: str | None
    technologies: list[str]
    updated_at: datetime
