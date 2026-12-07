import pytest
from httpx import AsyncClient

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
    assert (await client.put("/api/v1/settings", json=DEFAULTS)).status_code == 401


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
    response = await client.put("/api/v1/settings", json=chosen)
    assert response.status_code == 200, response.text
    assert response.json() == chosen
    assert (await client.get("/api/v1/settings")).json() == chosen
    # Settings don't leak into, or get wiped by, the profile.
    profile = (await client.get("/api/v1/profile")).json()
    assert "copilot_settings" not in profile


async def test_invalid_settings_are_rejected(client: AsyncClient) -> None:
    await register(client)
    bad = {**DEFAULTS, "answer_speed": "warp"}
    assert (await client.put("/api/v1/settings", json=bad)).status_code == 422
    unknown = {**DEFAULTS, "surprise": 1}
    assert (await client.put("/api/v1/settings", json=unknown)).status_code == 422
