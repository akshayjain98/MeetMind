"""Live meeting WebSocket, end to end through the real app (Starlette TestClient)."""

import time
import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text
from starlette.testclient import WebSocketTestSession
from starlette.websockets import WebSocketDisconnect

from app.models import AudioSource
from app.realtime.protocol import AudioFrame
from app.realtime.session import MeetingSession
from tests.api.conftest import ALLOWED_ORIGIN, BASE_URL, REGISTRATION
from tests.conftest import TEST_DATABASE_URL
from tests.realtime.audio_fixtures import frame, tone

pytestmark = pytest.mark.integration

ORIGIN = {"origin": ALLOWED_ORIGIN}


class RecordingConsumer:
    def __init__(self) -> None:
        self.events: list[tuple[str, Any]] = []

    async def on_start(self, meeting_id: uuid.UUID, sources: list[AudioSource]) -> None:
        self.events.append(("start", sources))

    async def on_audio(self, frame: AudioFrame) -> None:
        self.events.append(("audio", (frame.source, frame.seq)))

    async def on_source_state(self, source: AudioSource, state: str) -> None:
        self.events.append(("state", (source, state)))

    async def on_stop(self, *, ended: bool) -> None:
        self.events.append(("stop", ended))


@pytest.fixture
def consumer() -> RecordingConsumer:
    return RecordingConsumer()


@pytest.fixture(autouse=True)
def fast_timers(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(MeetingSession, "STATS_INTERVAL_S", 0.05)


@pytest.fixture
def http(app: FastAPI, consumer: RecordingConsumer) -> Iterator[TestClient]:
    with TestClient(app, base_url=BASE_URL) as client:
        # After startup: the lifespan installs the real (transcription) consumer factory.
        app.state.audio_consumer_factory = lambda meeting_id, emit: [consumer]
        assert client.post("/api/v1/auth/register", json=REGISTRATION).status_code == 201
        yield client


@pytest.fixture
def meeting_id(http: TestClient) -> str:
    project = http.post("/api/v1/projects", json={"name": "Payments"}).json()
    mid: str = http.post(f"/api/v1/projects/{project['id']}/meetings", json={}).json()["id"]
    return mid


def connect(http: TestClient, meeting_id: str) -> Any:
    ticket = http.post("/api/v1/auth/ws-ticket").json()["ticket"]
    return http.websocket_connect(
        f"/api/v1/ws/meetings/{meeting_id}?ticket={ticket}", headers=ORIGIN
    )


def start(ws: WebSocketTestSession, *sources: str) -> dict[str, Any]:
    ws.send_json({"type": "start", "sources": list(sources) or ["microphone"]})
    ready: dict[str, Any] = ws.receive_json()
    return ready


def next_event(ws: WebSocketTestSession, kind: str) -> dict[str, Any]:
    for _ in range(200):
        event: dict[str, Any] = ws.receive_json()
        if event["type"] == kind:
            return event
    raise AssertionError(f"no {kind} event")


def expect_close(ws: WebSocketTestSession, code: int) -> list[dict[str, Any]]:
    seen = []
    with pytest.raises(WebSocketDisconnect) as exc:
        for _ in range(200):
            seen.append(ws.receive_json())
    assert exc.value.code == code, seen
    return seen


def test_full_audio_session(http: TestClient, meeting_id: str, consumer: RecordingConsumer) -> None:
    with connect(http, meeting_id) as ws:
        ready = start(ws, "microphone", "tab")
        assert ready == {
            "type": "ready",
            "meeting_id": meeting_id,
            "protocol": 1,
            "sample_rate": 16000,
            "sources": ["microphone", "tab"],
        }
        assert http.get(f"/api/v1/meetings/{meeting_id}").json()["status"] == "live"

        for seq in range(5):
            ws.send_bytes(frame(AudioSource.MICROPHONE, seq))
        ws.send_bytes(frame(AudioSource.TAB, 0, pcm=b"\x00\x00" * 1600))
        ws.send_json({"type": "source_state", "source": "tab", "state": "muted"})
        ws.send_json({"type": "ping"})
        assert next_event(ws, "pong") == {"type": "pong"}

        stats = next_event(ws, "audio_stats")
        while stats["sources"]["microphone"]["frames"] < 5:
            stats = next_event(ws, "audio_stats")
        mic, tab = stats["sources"]["microphone"], stats["sources"]["tab"]
        assert mic["seconds"] == 0.5 and mic["gaps"] == 0 and mic["receiving"] is True
        assert mic["level_dbfs"] > -10
        assert tab["level_dbfs"] == -100 and tab["state"] == "muted"

        ws.send_json({"type": "stop"})
        events = expect_close(ws, 1000)
        assert events[-1] == {"type": "meeting_ended"}

    meeting = http.get(f"/api/v1/meetings/{meeting_id}").json()
    assert meeting["status"] == "ended"
    assert meeting["settings"]["sources"] == ["microphone", "tab"]

    kinds = [e[0] for e in consumer.events]
    assert kinds[0] == "start" and kinds[-1] == "stop"
    assert consumer.events[-1] == ("stop", True)
    assert [e[1] for e in consumer.events if e[0] == "audio"][:5] == [
        (AudioSource.MICROPHONE, i) for i in range(5)
    ]
    assert ("state", (AudioSource.TAB, "muted")) in consumer.events


def test_disconnect_keeps_meeting_live_for_reconnect(
    http: TestClient, meeting_id: str, consumer: RecordingConsumer
) -> None:
    with connect(http, meeting_id) as ws:
        start(ws)
    assert http.get(f"/api/v1/meetings/{meeting_id}").json()["status"] == "live"
    with connect(http, meeting_id) as ws:  # reconnect works
        assert start(ws)["type"] == "ready"
    _wait_for(lambda: ("stop", False) in consumer.events)


def test_new_connection_replaces_old(http: TestClient, meeting_id: str) -> None:
    with connect(http, meeting_id) as first:
        start(first)
        with connect(http, meeting_id) as second:
            start(second)
            events = expect_close(first, 4409)
            assert {
                "type": "error",
                "code": "replaced",
                "message": "Connected elsewhere.",
            } in events
            second.send_json({"type": "ping"})
            assert next_event(second, "pong")


def test_ending_via_rest_closes_live_connection(http: TestClient, meeting_id: str) -> None:
    with connect(http, meeting_id) as ws:
        start(ws)
        assert http.post(f"/api/v1/meetings/{meeting_id}/end").status_code == 200
        events = expect_close(ws, 1000)
        assert events[-1] == {"type": "meeting_ended"}


def test_ended_meeting_rejects_connections(http: TestClient, meeting_id: str) -> None:
    http.post(f"/api/v1/meetings/{meeting_id}/end")
    with connect(http, meeting_id) as ws:
        events = expect_close(ws, 4410)
        assert events[0]["code"] == "meeting_ended"


def test_unknown_or_foreign_meeting(http: TestClient) -> None:
    with connect(http, str(uuid.uuid4())) as ws:
        expect_close(ws, 4404)

    # A meeting owned by someone else looks exactly like a missing one.
    foreign = _insert_foreign_meeting()
    with connect(http, foreign) as ws:
        expect_close(ws, 4404)


@pytest.mark.parametrize(
    ("messages", "fragment"),
    [
        ([b"binary first"], "First message must be"),
        (['{"type":"ping"}'], "First message must be"),
        (['{"type":"start","sources":["microphone"]}', frame(AudioSource.TAB, 0)], "not announced"),
        (['{"type":"start","sources":["microphone"]}', b"\x02" + b"\x00" * 13], "version"),
        (['{"type":"start","sources":["microphone"]}', "garbage"], "Invalid control message"),
        (
            ['{"type":"start","sources":["microphone"]}', '{"type":"start","sources":["tab"]}'],
            "already started",
        ),
    ],
)
def test_protocol_violations_close_4400(
    http: TestClient, meeting_id: str, messages: list[str | bytes], fragment: str
) -> None:
    with connect(http, meeting_id) as ws:
        for message in messages:
            if isinstance(message, bytes):
                ws.send_bytes(message)
            else:
                ws.send_text(message)
        events = expect_close(ws, 4400)
        errors = [e for e in events if e["type"] == "error"]
        assert errors and fragment in errors[-1]["message"]


def test_rate_limit(http: TestClient, meeting_id: str) -> None:
    with connect(http, meeting_id) as ws:
        start(ws)
        for seq in range(6):  # 6 s of audio at once; burst allowance is 4 s
            ws.send_bytes(frame(AudioSource.MICROPHONE, seq, pcm=tone(16_000)))
        expect_close(ws, 4429)


def test_idle_timeout(http: TestClient, meeting_id: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(MeetingSession, "IDLE_TIMEOUT_S", 0.3)
    with connect(http, meeting_id) as ws:
        start(ws)
        expect_close(ws, 4408)


def test_ticket_is_still_required(http: TestClient, meeting_id: str) -> None:
    with (
        pytest.raises(WebSocketDisconnect) as exc,
        http.websocket_connect(f"/api/v1/ws/meetings/{meeting_id}?ticket=forged", headers=ORIGIN),
    ):
        pass
    assert exc.value.code == 1008


# ------------------------------------------------------------------ helpers


def _wait_for(condition: Any, timeout: float = 2.0) -> None:
    deadline = time.monotonic() + timeout
    while not condition():
        if time.monotonic() > deadline:
            raise AssertionError("condition not met")
        time.sleep(0.01)


def _insert_foreign_meeting() -> str:
    """Insert another user's project + meeting with a short-lived sync connection."""
    import asyncio

    from sqlalchemy.ext.asyncio import create_async_engine

    async def insert() -> str:
        engine = create_async_engine(TEST_DATABASE_URL)
        async with engine.begin() as conn:
            profile_id = (
                await conn.execute(
                    text(
                        "INSERT INTO user_profiles (username, password_hash, full_name) "
                        "VALUES ('mallory', 'x', 'M') RETURNING id"
                    )
                )
            ).scalar_one()
            project_id = (
                await conn.execute(
                    text("INSERT INTO projects (profile_id, name) VALUES (:p, 'S') RETURNING id"),
                    {"p": profile_id},
                )
            ).scalar_one()
            meeting_id = (
                await conn.execute(
                    text("INSERT INTO meetings (project_id) VALUES (:p) RETURNING id"),
                    {"p": project_id},
                )
            ).scalar_one()
        await engine.dispose()
        return str(meeting_id)

    return asyncio.run(insert())


class Downstream(RecordingConsumer):
    """Stands in for the copilot: has an unanswered turn when the connection closes."""

    def __init__(self, log: list[str], unfinished: list[str]) -> None:
        super().__init__()
        self.log = log
        self.unfinished = unfinished
        self.adopted: list[Any] = []

    def take_unfinished(self) -> list[str]:
        taken, self.unfinished = self.unfinished, []
        return taken

    async def adopt(self, items: list[Any]) -> None:
        self.adopted.extend(item.segment for item in items)

    async def on_stop(self, *, ended: bool) -> None:
        self.log.append("downstream")
        await super().on_stop(ended=ended)


class Upstream(RecordingConsumer):
    """Stands in for transcription."""

    def __init__(self, log: list[str]) -> None:
        super().__init__()
        self.log = log

    async def on_stop(self, *, ended: bool) -> None:
        self.log.append("upstream")
        await super().on_stop(ended=ended)


def test_an_unanswered_turn_survives_a_reconnect(
    app: FastAPI, http: TestClient, meeting_id: str
) -> None:
    log: list[str] = []
    made: list[Downstream] = []

    def factory(mid: uuid.UUID, emit: Any) -> list[Any]:
        downstream = Downstream(log, ["the question"] if not made else [])
        made.append(downstream)
        return [Upstream(log), downstream]

    app.state.audio_consumer_factory = factory
    with connect(http, meeting_id) as ws:
        start(ws)
    _wait_for(lambda: log == ["downstream", "upstream"])  # the copilot stops first
    with connect(http, meeting_id) as ws:
        start(ws)
        _wait_for(lambda: made[1].adopted == ["the question"])


def test_a_stale_connection_does_not_take_over(
    app: FastAPI, http: TestClient, meeting_id: str, consumer: RecordingConsumer
) -> None:
    from app.realtime.registry import SessionRegistry

    registry: SessionRegistry = app.state.session_registry
    real_next = registry.next_order
    # This connection looks older than the one already holding the meeting.
    with connect(http, meeting_id) as fresh:
        start(fresh)
        registry.next_order = lambda: 0  # type: ignore[method-assign]
        try:
            with connect(http, meeting_id) as stale:
                start(stale)
                expect_close(stale, 4409)
        finally:
            registry.next_order = real_next  # type: ignore[method-assign]
        fresh.send_json({"type": "ping"})
        assert next_event(fresh, "pong")
