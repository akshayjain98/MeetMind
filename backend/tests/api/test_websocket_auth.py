"""WebSocket authentication: Origin allowlist (middleware) + single-use ticket (dependency).

Uses Starlette's sync TestClient, since httpx has no WebSocket support. The app runs in the
client's own event loop thread.
"""

from collections.abc import Iterator

import pytest
from fastapi import FastAPI, WebSocket
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.api.deps import WebSocketProfileId
from tests.api.conftest import ALLOWED_ORIGIN, BASE_URL, REGISTRATION

pytestmark = pytest.mark.integration


@pytest.fixture
def ws_client(app: FastAPI) -> Iterator[TestClient]:
    @app.websocket("/ws-test")
    async def ws_probe(websocket: WebSocket, profile_id: WebSocketProfileId) -> None:
        await websocket.accept()
        await websocket.send_json({"profile_id": str(profile_id)})
        await websocket.close()

    with TestClient(app, base_url=BASE_URL) as client:
        yield client


def _ticket(client: TestClient) -> tuple[str, str]:
    profile = client.post("/api/v1/auth/register", json=REGISTRATION).json()
    ticket = client.post("/api/v1/auth/ws-ticket").json()["ticket"]
    return profile["id"], ticket


def test_valid_ticket_and_origin_connects(ws_client: TestClient) -> None:
    profile_id, ticket = _ticket(ws_client)
    with ws_client.websocket_connect(
        f"/ws-test?ticket={ticket}", headers={"origin": ALLOWED_ORIGIN}
    ) as ws:
        assert ws.receive_json() == {"profile_id": profile_id}


def test_ticket_cannot_be_reused(ws_client: TestClient) -> None:
    _, ticket = _ticket(ws_client)
    url, headers = f"/ws-test?ticket={ticket}", {"origin": ALLOWED_ORIGIN}
    with ws_client.websocket_connect(url, headers=headers) as ws:
        ws.receive_json()
    with (
        pytest.raises(WebSocketDisconnect) as exc,
        ws_client.websocket_connect(url, headers=headers),
    ):
        pass
    assert exc.value.code == 1008


@pytest.mark.parametrize("query", ["", "?ticket=", "?ticket=forged"])
def test_missing_or_invalid_ticket_rejected(ws_client: TestClient, query: str) -> None:
    with (
        pytest.raises(WebSocketDisconnect) as exc,
        ws_client.websocket_connect(f"/ws-test{query}", headers={"origin": ALLOWED_ORIGIN}),
    ):
        pass
    assert exc.value.code == 1008


@pytest.mark.parametrize("headers", [{"origin": "https://attacker.example"}, {}])
def test_foreign_or_missing_origin_rejected(ws_client: TestClient, headers: dict[str, str]) -> None:
    _, ticket = _ticket(ws_client)
    with (
        pytest.raises(WebSocketDisconnect) as exc,
        ws_client.websocket_connect(f"/ws-test?ticket={ticket}", headers=headers),
    ):
        pass
    assert exc.value.code == 1008
