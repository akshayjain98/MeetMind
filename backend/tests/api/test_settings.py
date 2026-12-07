import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from app.models import PreparedAnswer
from tests.api.conftest import register

pytestmark = pytest.mark.integration

DEFAULTS = {
    "answer_speed": "balanced",
    "answer_style": "script",
    "mini_text_size": "large",
    "show_live_words": True,
}


async def test_settings_require_auth(client: AsyncClient) -> None:
    assert (await client.get("/api/v1/settings")).status_code == 401
    assert (await client.patch("/api/v1/settings", json=DEFAULTS)).status_code == 401


async def test_new_user_gets_defaults(client: AsyncClient) -> None:
    await register(client)
    response = await client.get("/api/v1/settings")
    assert response.status_code == 200
    assert response.json() == DEFAULTS


async def test_settings_round_trip(client: AsyncClient) -> None:
    await register(client)
    chosen = {
        "answer_speed": "fastest",
        "answer_style": "points",
        "mini_text_size": "huge",
        "show_live_words": False,
    }
    response = await client.patch("/api/v1/settings", json=chosen)
    assert response.status_code == 200, response.text
    assert response.json() == chosen
    assert (await client.get("/api/v1/settings")).json() == chosen
    # Settings don't leak into, or get wiped by, the profile.
    profile = (await client.get("/api/v1/profile")).json()
    assert "copilot_settings" not in profile


async def test_invalid_settings_are_rejected(client: AsyncClient) -> None:
    await register(client)
    bad = {**DEFAULTS, "answer_speed": "warp"}
    assert (await client.patch("/api/v1/settings", json=bad)).status_code == 422
    unknown = {**DEFAULTS, "surprise": 1}
    assert (await client.patch("/api/v1/settings", json=unknown)).status_code == 422


async def test_each_change_keeps_the_other_settings(client: AsyncClient) -> None:
    await register(client)
    await client.patch("/api/v1/settings", json={"answer_style": "points"})
    response = await client.patch("/api/v1/settings", json={"mini_text_size": "huge"})
    assert response.json() == {**DEFAULTS, "answer_style": "points", "mini_text_size": "huge"}
    assert (await client.patch("/api/v1/settings", json={"answer_style": None})).status_code == 422


async def test_changing_answer_style_rewrites_prepared_answers(
    client: AsyncClient, app: FastAPI, engine: AsyncEngine
) -> None:
    await register(client)
    project = (await client.post("/api/v1/projects", json={"name": "Ledger"})).json()
    base = f"/api/v1/projects/{project['id']}/prep/answers"
    generated = (await client.post(base, json={"question": "Why Kafka?"})).json()
    mine = (await client.post(base, json={"question": "What was your role?"})).json()
    await app.state.prep_worker.drain()
    edited = await client.put(
        f"{base}/{mine['id']}", json={"question": mine["question"], "answer_text": "I led it."}
    )
    assert edited.status_code == 200, edited.text
    await app.state.prep_worker.drain()

    async def styles() -> dict[str, tuple[str | None, str]]:
        async with async_sessionmaker(engine)() as db:
            rows = await db.scalars(select(PreparedAnswer))
            return {str(r.id): (r.answer_style, r.answer_text) for r in rows}

    assert (await styles())[generated["id"]][0] == "script"
    await client.patch("/api/v1/settings", json={"answer_style": "points"})
    await app.state.prep_worker.drain()
    after = await styles()
    assert after[generated["id"]][0] == "points"  # rewritten in the new style
    assert after[mine["id"]][1] == "I led it."  # the user's own text is left alone
