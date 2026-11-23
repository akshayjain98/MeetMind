from collections.abc import AsyncIterator

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from tests.api.conftest import ALLOWED_ORIGIN, BASE_URL, register

pytestmark = pytest.mark.integration


async def test_request_id_generated_and_returned(client: AsyncClient) -> None:
    response = await client.get("/api/v1/auth/me")
    request_id = response.headers["x-request-id"]
    assert len(request_id) == 32
    assert response.json()["error"]["request_id"] == request_id


async def test_valid_incoming_request_id_is_propagated(client: AsyncClient) -> None:
    response = await client.get("/api/v1/health", headers={"x-request-id": "trace-abc.123"})
    assert response.headers["x-request-id"] == "trace-abc.123"


async def test_malicious_request_id_is_replaced(client: AsyncClient) -> None:
    response = await client.get("/api/v1/health", headers={"x-request-id": "bad id\twith spaces"})
    assert response.headers["x-request-id"] != "bad id\twith spaces"


async def test_untrusted_host_rejected(client: AsyncClient) -> None:
    response = await client.get("/api/v1/health", headers={"host": "attacker.example"})
    assert response.status_code == 400


async def test_cross_origin_state_change_blocked(client: AsyncClient) -> None:
    await register(client)
    response = await client.post(
        "/api/v1/auth/logout", headers={"origin": "https://attacker.example"}
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden"
    # Session survived the blocked request.
    assert (await client.get("/api/v1/auth/me")).status_code == 200


async def test_allowed_origin_state_change_permitted(client: AsyncClient) -> None:
    await register(client)
    response = await client.post("/api/v1/auth/logout", headers={"origin": ALLOWED_ORIGIN})
    assert response.status_code == 204


async def test_cors_preflight_for_allowed_origin(client: AsyncClient) -> None:
    response = await client.options(
        "/api/v1/auth/login",
        headers={"origin": ALLOWED_ORIGIN, "access-control-request-method": "POST"},
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == ALLOWED_ORIGIN
    assert response.headers["access-control-allow-credentials"] == "true"


async def test_cors_not_granted_to_foreign_origin(client: AsyncClient) -> None:
    response = await client.get("/api/v1/health", headers={"origin": "https://attacker.example"})
    assert "access-control-allow-origin" not in response.headers


async def test_unknown_route_uses_error_envelope(client: AsyncClient) -> None:
    response = await client.get("/api/v1/does-not-exist")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


async def test_unhandled_exception_returns_generic_500(app: FastAPI) -> None:
    @app.get("/boom")
    async def boom() -> None:
        raise RuntimeError("secret internal detail")

    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url=BASE_URL) as http:
        response = await http.get("/boom")
    assert response.status_code == 500
    body = response.json()
    assert body["error"]["code"] == "internal_error"
    assert body["error"]["request_id"]
    assert "secret internal detail" not in response.text


async def test_oversized_body_rejected_by_content_length(client: AsyncClient) -> None:
    payload = "x" * 1_100_000
    response = await client.post(
        "/api/v1/auth/login",
        content=payload,
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "content_too_large"


async def test_oversized_chunked_body_rejected(client: AsyncClient) -> None:
    async def chunks() -> AsyncIterator[bytes]:
        for _ in range(12):
            yield b"x" * 100_000

    response = await client.post(
        "/api/v1/auth/login", content=chunks(), headers={"content-type": "application/json"}
    )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "content_too_large"
