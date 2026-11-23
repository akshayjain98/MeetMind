import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.models import Meeting, Project, UserProfile
from tests.api.conftest import register

pytestmark = pytest.mark.integration


async def project_id(client: AsyncClient) -> str:
    response = await client.post("/api/v1/projects", json={"name": "Payments"})
    pid: str = response.json()["id"]
    return pid


async def test_create_list_get_end(client: AsyncClient) -> None:
    await register(client)
    pid = await project_id(client)

    created = await client.post(f"/api/v1/projects/{pid}/meetings", json={"title": "  Round 1 "})
    assert created.status_code == 201
    meeting = created.json()
    assert meeting["status"] == "created"
    assert meeting["title"] == "Round 1"
    assert meeting["started_at"] is None

    untitled = (await client.post(f"/api/v1/projects/{pid}/meetings", json={})).json()
    listing = (await client.get(f"/api/v1/projects/{pid}/meetings")).json()
    assert [m["id"] for m in listing] == [untitled["id"], meeting["id"]]  # newest first

    assert (await client.get(f"/api/v1/meetings/{meeting['id']}")).json()["id"] == meeting["id"]

    ended = (await client.post(f"/api/v1/meetings/{meeting['id']}/end")).json()
    assert ended["status"] == "ended"
    assert ended["started_at"] is not None and ended["ended_at"] is not None
    again = (await client.post(f"/api/v1/meetings/{meeting['id']}/end")).json()
    assert again["ended_at"] == ended["ended_at"]  # idempotent


async def test_meetings_require_auth(client: AsyncClient) -> None:
    assert (await client.get(f"/api/v1/meetings/{uuid.uuid4()}")).status_code == 401


async def test_other_owners_meetings_are_invisible(
    client: AsyncClient, engine: AsyncEngine
) -> None:
    await register(client)
    async with AsyncSession(engine, expire_on_commit=False) as session:
        meeting = Meeting(
            project=Project(
                profile=UserProfile(username="mallory", password_hash="x", full_name="M"), name="S"
            )
        )
        session.add(meeting)
        await session.commit()
    assert (await client.get(f"/api/v1/meetings/{meeting.id}")).status_code == 404
    assert (await client.post(f"/api/v1/meetings/{meeting.id}/end")).status_code == 404
    assert (await client.get(f"/api/v1/projects/{meeting.project_id}/meetings")).status_code == 404
    assert (
        await client.post(f"/api/v1/projects/{meeting.project_id}/meetings", json={})
    ).status_code == 404
