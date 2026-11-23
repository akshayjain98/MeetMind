import uuid
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.models import Meeting, Project, UserProfile
from tests.api.conftest import register

pytestmark = pytest.mark.integration

PROJECT: dict[str, Any] = {
    "name": "Payments Platform",
    "overview": "Card payments for 2M merchants.",
    "country": "Germany",
    "role": "Tech Lead",
    "technologies": ["FastAPI", "PostgreSQL", "Kafka"],
    "architecture": "Event-driven microservices.",
    "features": [{"name": "Refunds", "description": "Partial and full refunds"}],
    "contribution": "Designed the ledger service.",
    "challenges": [
        {"challenge": "Double charges", "solution": "Idempotency keys", "outcome": "Zero dupes"}
    ],
    "implementation_details": "Outbox pattern for exactly-once publishing.",
}


async def create(client: AsyncClient, **overrides: Any) -> dict[str, Any]:
    response = await client.post("/api/v1/projects", json={**PROJECT, **overrides})
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


async def test_projects_require_auth(client: AsyncClient) -> None:
    assert (await client.get("/api/v1/projects")).status_code == 401
    assert (await client.post("/api/v1/projects", json=PROJECT)).status_code == 401


async def test_create_get_list(client: AsyncClient) -> None:
    await register(client)
    created = await create(client)
    for key, value in PROJECT.items():
        assert created[key] == value, key

    fetched = (await client.get(f"/api/v1/projects/{created['id']}")).json()
    assert fetched == created

    listing = (await client.get("/api/v1/projects")).json()
    assert [p["id"] for p in listing] == [created["id"]]
    assert set(listing[0]) == {"id", "name", "role", "technologies", "updated_at"}


async def test_minimal_project(client: AsyncClient) -> None:
    await register(client)
    created = await create(client, **{k: None for k in ("overview", "architecture")}, name="Tiny")
    assert created["overview"] is None


async def test_update_replaces_fields(client: AsyncClient) -> None:
    await register(client)
    created = await create(client)
    response = await client.put(
        f"/api/v1/projects/{created['id']}", json={"name": "Renamed", "technologies": ["Go"]}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["name"] == "Renamed"
    assert body["technologies"] == ["Go"]
    assert body["features"] == []
    assert body["updated_at"] > created["updated_at"]


async def test_duplicate_name_conflicts_on_create_and_update(client: AsyncClient) -> None:
    await register(client)
    await create(client, name="One")
    two = await create(client, name="Two")

    dup = await client.post("/api/v1/projects", json={**PROJECT, "name": "One"})
    assert dup.status_code == 409
    assert "One" in dup.json()["error"]["message"]

    rename = await client.put(f"/api/v1/projects/{two['id']}", json={**PROJECT, "name": "One"})
    assert rename.status_code == 409

    # Saving a project under its own name is not a conflict.
    same = await client.put(f"/api/v1/projects/{two['id']}", json={**PROJECT, "name": "Two"})
    assert same.status_code == 200


async def test_delete_cascades(client: AsyncClient, engine: AsyncEngine) -> None:
    await register(client)
    created = await create(client)
    async with AsyncSession(engine, expire_on_commit=False) as session:
        meeting = Meeting(project_id=uuid.UUID(created["id"]))
        session.add(meeting)
        await session.commit()
        assert await session.get(Meeting, meeting.id) is not None

    assert (await client.delete(f"/api/v1/projects/{created['id']}")).status_code == 204
    assert (await client.get(f"/api/v1/projects/{created['id']}")).status_code == 404
    async with AsyncSession(engine) as session:
        assert await session.get(Meeting, meeting.id) is None


async def test_unknown_or_malformed_id(client: AsyncClient) -> None:
    await register(client)
    assert (await client.get(f"/api/v1/projects/{uuid.uuid4()}")).status_code == 404
    assert (await client.get("/api/v1/projects/not-a-uuid")).status_code == 422


async def test_other_owners_projects_are_invisible(
    client: AsyncClient, engine: AsyncEngine
) -> None:
    """Project-level authorization: someone else's project behaves exactly like a missing one."""
    await register(client)
    async with AsyncSession(engine, expire_on_commit=False) as session:
        other = UserProfile(username="mallory", password_hash="x", full_name="Mallory")
        foreign = Project(profile=other, name="Secret")
        session.add(foreign)
        await session.commit()
    url = f"/api/v1/projects/{foreign.id}"

    assert (await client.get(url)).status_code == 404
    assert (await client.put(url, json=PROJECT)).status_code == 404
    assert (await client.delete(url)).status_code == 404
    assert (await client.get("/api/v1/projects")).json() == []
    # Same name as someone else's project is fine.
    await create(client, name="Secret")

    async with AsyncSession(engine) as session:
        assert await session.get(Project, foreign.id) is not None  # untouched
