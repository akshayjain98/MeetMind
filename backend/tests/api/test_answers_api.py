"""Question → answer over the real meeting WebSocket, and the answers/meetings REST endpoints."""

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.config import Settings
from app.main import create_app
from app.models import AudioSource, Meeting, Project, UserProfile
from app.realtime.session import MeetingSession
from tests.api.conftest import ALLOWED_ORIGIN, BASE_URL, REGISTRATION
from tests.realtime.audio_fixtures import frame
from tests.stt.helpers import SILENCE, SPEECH

pytestmark = pytest.mark.integration


@pytest.fixture
def scripted_app(settings: Settings, clean_db: None) -> FastAPI:
    # The fake STT "hears" this question for every utterance.
    return create_app(
        settings.model_copy(update={"stt_fake_script": ["How did you build the ledger?"]})
    )


@pytest.fixture
def http(scripted_app: FastAPI, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setattr(MeetingSession, "STATS_INTERVAL_S", 60)
    with TestClient(scripted_app, base_url=BASE_URL) as client:
        assert client.post("/api/v1/auth/register", json=REGISTRATION).status_code == 201
        yield client


def events_until(ws: Any, kind: str, limit: int = 300) -> list[dict[str, Any]]:
    seen = []
    for _ in range(limit):
        event = ws.receive_json()
        seen.append(event)
        if event["type"] == kind:
            return seen
    raise AssertionError(f"no {kind}; saw {[e['type'] for e in seen]}")


def test_interviewer_question_gets_an_answer_over_the_socket(http: TestClient) -> None:
    project = http.post(
        "/api/v1/projects",
        json={
            "name": "Ledger",
            "overview": "Double-entry ledger for card payments. Launched 2023.",
        },
    ).json()
    meeting_id = http.post(
        f"/api/v1/projects/{project['id']}/meetings", json={"title": "R1"}
    ).json()["id"]
    ticket = http.post("/api/v1/auth/ws-ticket").json()["ticket"]

    with http.websocket_connect(
        f"/api/v1/ws/meetings/{meeting_id}?ticket={ticket}", headers={"origin": ALLOWED_ORIGIN}
    ) as ws:
        ws.send_json({"type": "start", "sources": ["tab"]})
        assert ws.receive_json()["type"] == "ready"
        for seq in range(15):
            ws.send_bytes(frame(AudioSource.TAB, seq, SPEECH))
        for seq in range(15, 25):
            ws.send_bytes(frame(AudioSource.TAB, seq, SILENCE))

        events = events_until(ws, "answer_completed")
        kinds = [e["type"] for e in events]
        assert (
            kinds.index("transcript_final")
            < kinds.index("answer_started")
            < kinds.index("answer_delta")
        )
        completed = events[-1]["answer"]
        assert completed["question_text"] == "How did you build the ledger?"
        assert completed["answer_text"].startswith(("In that project", "Sure."))
        ws.send_json({"type": "stop"})
        # Wait for the server to confirm; leaving the context early tears the session down.
        events_until(ws, "meeting_ended")

    answers = http.get(f"/api/v1/meetings/{meeting_id}/answers").json()
    assert [a["status"] for a in answers] == ["completed"]
    assert answers[0]["trigger_segment_id"] is not None

    [summary] = http.get("/api/v1/meetings").json()
    assert summary["id"] == meeting_id
    assert summary["project_name"] == "Ledger"
    assert summary["status"] == "ended"
    assert summary["answer_count"] == 1 and summary["segment_count"] == 1


def test_answer_cancel_message_is_accepted(http: TestClient) -> None:
    project = http.post("/api/v1/projects", json={"name": "Ledger"}).json()
    meeting_id = http.post(f"/api/v1/projects/{project['id']}/meetings", json={}).json()["id"]
    ticket = http.post("/api/v1/auth/ws-ticket").json()["ticket"]
    with http.websocket_connect(
        f"/api/v1/ws/meetings/{meeting_id}?ticket={ticket}", headers={"origin": ALLOWED_ORIGIN}
    ) as ws:
        ws.send_json({"type": "start", "sources": ["tab"]})
        ws.receive_json()
        # Unknown answer id: harmless no-op, the connection stays healthy.
        ws.send_json({"type": "answer_cancel", "answer_id": "00000000-0000-4000-8000-000000000000"})
        ws.send_json({"type": "ping"})
        assert events_until(ws, "pong")[-1] == {"type": "pong"}


async def test_answers_and_meetings_are_owner_scoped(client: Any, engine: AsyncEngine) -> None:
    from tests.api.conftest import register

    await register(client)
    async with AsyncSession(engine, expire_on_commit=False) as session:
        foreign = Meeting(
            project=Project(
                profile=UserProfile(username="mallory", password_hash="x", full_name="M"), name="S"
            )
        )
        session.add(foreign)
        await session.commit()
    assert (await client.get(f"/api/v1/meetings/{foreign.id}/answers")).status_code == 404
    assert (await client.get("/api/v1/meetings")).json() == []
    assert (await client.get("/api/v1/meetings")).status_code == 200
