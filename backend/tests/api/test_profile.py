from typing import Any

import pytest
from httpx import AsyncClient

from tests.api.conftest import register

pytestmark = pytest.mark.integration

FULL_PROFILE: dict[str, Any] = {
    "full_name": "Alice Doe",
    "headline": "Senior Backend Engineer",
    "summary": "Builds payment systems.",
    "years_of_experience": 8.5,
    "experience": [
        {
            "company": "Acme",
            "title": "Tech Lead",
            "start": "2021-03",
            "end": None,
            "highlights": ["Led migration to event sourcing"],
        }
    ],
    "technical_skills": [{"name": "Python", "level": "expert", "years": 8}],
    "responsibilities": ["System design", "Mentoring"],
    "communication_style": {
        "tone": "technical",
        "answer_length": "standard",
        "language": "en",
        "notes": "Avoid buzzwords",
    },
}


async def test_profile_requires_auth(client: AsyncClient) -> None:
    assert (await client.get("/api/v1/profile")).status_code == 401
    assert (await client.put("/api/v1/profile", json=FULL_PROFILE)).status_code == 401


async def test_new_profile_has_defaults(client: AsyncClient) -> None:
    await register(client)
    body = (await client.get("/api/v1/profile")).json()
    assert body["username"] == "alice"
    assert body["full_name"] == "Alice Doe"
    assert body["experience"] == []
    assert body["communication_style"]["answer_length"] == "brief"
    assert "password_hash" not in body


async def test_update_round_trips(client: AsyncClient) -> None:
    await register(client)
    before = (await client.get("/api/v1/profile")).json()

    response = await client.put("/api/v1/profile", json=FULL_PROFILE)
    assert response.status_code == 200, response.text
    updated = response.json()
    for key, value in FULL_PROFILE.items():
        assert updated[key] == value, key
    assert updated["updated_at"] > before["updated_at"]

    assert (await client.get("/api/v1/profile")).json() == updated


async def test_update_is_full_replacement(client: AsyncClient) -> None:
    await register(client)
    await client.put("/api/v1/profile", json=FULL_PROFILE)
    body = (await client.put("/api/v1/profile", json={"full_name": "Alice Doe"})).json()
    assert body["headline"] is None
    assert body["technical_skills"] == []


async def test_username_cannot_be_changed_through_profile(client: AsyncClient) -> None:
    await register(client)
    response = await client.put("/api/v1/profile", json={**FULL_PROFILE, "username": "mallory"})
    assert response.status_code == 422


async def test_nested_validation_errors_have_paths(client: AsyncClient) -> None:
    await register(client)
    bad = {**FULL_PROFILE, "experience": [{"company": "Acme", "title": "", "start": "2021-99"}]}
    response = await client.put("/api/v1/profile", json=bad)
    assert response.status_code == 422
    locs = {tuple(d["loc"]) for d in response.json()["error"]["details"]}
    assert ("body", "experience", 0, "title") in locs
    assert ("body", "experience", 0, "start") in locs
