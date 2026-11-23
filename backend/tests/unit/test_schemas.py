from typing import Any

import pytest
from pydantic import ValidationError

from app.schemas.profile import CommunicationStyle, ExperienceEntry, ProfileUpdate
from app.schemas.project import ProjectCreate


def profile(**overrides: Any) -> dict[str, Any]:
    return {"full_name": "Alice Doe", **overrides}


def test_profile_defaults() -> None:
    p = ProfileUpdate.model_validate(profile())
    assert p.experience == [] and p.technical_skills == [] and p.responsibilities == []
    assert p.communication_style == CommunicationStyle(
        tone="conversational", answer_length="brief", language="en", notes=None
    )


def test_blank_optional_strings_become_null() -> None:
    p = ProfileUpdate.model_validate(profile(headline="   ", summary=""))
    assert p.headline is None and p.summary is None


def test_strings_are_trimmed() -> None:
    assert ProfileUpdate.model_validate(profile(full_name="  Alice  ")).full_name == "Alice"


@pytest.mark.parametrize(
    "entry",
    [
        {"company": "Acme", "title": "Dev", "start": "2024-13"},
        {"company": "Acme", "title": "Dev", "start": "2024-1"},
        {"company": "Acme", "title": "Dev", "start": "2024-05", "end": "2023-01"},
        {"company": "", "title": "Dev"},
        {"company": "Acme", "title": "Dev", "highlights": ["x"] * 21},
        {"company": "Acme", "title": "Dev", "unknown": 1},
    ],
)
def test_invalid_experience_rejected(entry: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        ExperienceEntry.model_validate(entry)


def test_experience_open_ended_is_allowed() -> None:
    e = ExperienceEntry.model_validate({"company": "Acme", "title": "Dev", "start": "2020-01"})
    assert e.end is None


def test_duplicate_skills_rejected_case_insensitively() -> None:
    with pytest.raises(ValidationError, match="duplicate skill"):
        ProfileUpdate.model_validate(
            profile(technical_skills=[{"name": "Python"}, {"name": "python"}])
        )


@pytest.mark.parametrize(
    "style",
    [{"tone": "sarcastic"}, {"answer_length": "epic"}, {"language": "English"}],
)
def test_invalid_communication_style_rejected(style: dict[str, str]) -> None:
    with pytest.raises(ValidationError):
        CommunicationStyle.model_validate(style)


def test_list_caps_enforced() -> None:
    with pytest.raises(ValidationError):
        ProfileUpdate.model_validate(profile(responsibilities=["x"] * 51))


def test_long_text_capped() -> None:
    with pytest.raises(ValidationError):
        ProjectCreate.model_validate({"name": "P", "overview": "x" * 20_001})


def test_technologies_deduped_preserving_first_spelling() -> None:
    p = ProjectCreate.model_validate(
        {"name": "P", "technologies": ["FastAPI", "postgres", "fastapi", " Postgres "]}
    )
    assert p.technologies == ["FastAPI", "postgres"]


def test_project_name_required() -> None:
    with pytest.raises(ValidationError):
        ProjectCreate.model_validate({"name": "   "})
