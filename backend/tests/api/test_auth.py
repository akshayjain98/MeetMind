import pytest
from httpx import AsyncClient

from tests.api.conftest import REGISTRATION, register

pytestmark = pytest.mark.integration


async def test_status_reflects_registration(client: AsyncClient) -> None:
    assert (await client.get("/api/v1/auth/status")).json() == {"registered": False}
    await register(client)
    assert (await client.get("/api/v1/auth/status")).json() == {"registered": True}


async def test_register_returns_profile_and_sets_hardened_cookie(client: AsyncClient) -> None:
    response = await client.post("/api/v1/auth/register", json=REGISTRATION)
    assert response.status_code == 201
    body = response.json()
    assert body["username"] == "alice"  # normalized
    assert body["full_name"] == "Alice Doe"
    assert set(body) == {"id", "username", "full_name"}  # never the password hash

    cookie = response.headers["set-cookie"].lower()
    assert cookie.startswith("meetmind_session=")
    assert "httponly" in cookie
    assert "samesite=strict" in cookie
    assert "path=/" in cookie


async def test_second_registration_rejected(client: AsyncClient) -> None:
    await register(client)
    response = await client.post(
        "/api/v1/auth/register", json={**REGISTRATION, "username": "mallory"}
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "conflict"


async def test_me_requires_session(client: AsyncClient) -> None:
    response = await client.get("/api/v1/auth/me")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthenticated"


async def test_me_returns_current_profile(client: AsyncClient) -> None:
    created = await register(client)
    response = await client.get("/api/v1/auth/me")
    assert response.status_code == 200
    assert response.json() == created


async def test_forged_cookie_rejected(client: AsyncClient) -> None:
    client.cookies.set("meetmind_session", "forged.token.value")
    assert (await client.get("/api/v1/auth/me")).status_code == 401


async def test_logout_then_login(client: AsyncClient) -> None:
    await register(client)
    assert (await client.post("/api/v1/auth/logout")).status_code == 204
    assert (await client.get("/api/v1/auth/me")).status_code == 401

    response = await client.post(
        "/api/v1/auth/login",
        json={"username": "  ALICE ", "password": REGISTRATION["password"]},
    )
    assert response.status_code == 200
    assert (await client.get("/api/v1/auth/me")).status_code == 200


@pytest.mark.parametrize(
    "credentials",
    [
        {"username": "alice", "password": "wrong password!!"},
        {"username": "nobody", "password": REGISTRATION["password"]},
    ],
)
async def test_login_failure_is_generic(client: AsyncClient, credentials: dict[str, str]) -> None:
    await register(client)
    client.cookies.clear()
    response = await client.post("/api/v1/auth/login", json=credentials)
    assert response.status_code == 401
    # Same message for unknown user and bad password: no username enumeration.
    assert response.json()["error"]["message"] == "Invalid username or password."
    assert "set-cookie" not in response.headers


@pytest.mark.parametrize(
    "payload",
    [
        {**REGISTRATION, "password": "short"},
        {**REGISTRATION, "username": "a"},
        {**REGISTRATION, "username": "bad name!"},
        {**REGISTRATION, "full_name": "   "},
        {**REGISTRATION, "is_admin": True},  # extra fields forbidden
    ],
)
async def test_register_validation(client: AsyncClient, payload: dict[str, object]) -> None:
    response = await client.post("/api/v1/auth/register", json=payload)
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    # Submitted values are never echoed back (e.g. passwords).
    assert REGISTRATION["password"] not in response.text
    assert all(set(d) == {"loc", "msg", "type"} for d in error["details"])


async def test_ws_ticket_requires_session(client: AsyncClient) -> None:
    assert (await client.post("/api/v1/auth/ws-ticket")).status_code == 401


async def test_ws_ticket_issued(client: AsyncClient) -> None:
    await register(client)
    response = await client.post("/api/v1/auth/ws-ticket")
    assert response.status_code == 200
    body = response.json()
    assert len(body["ticket"]) >= 32
    assert body["expires_in_seconds"] == 30
