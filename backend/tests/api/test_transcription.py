"""TranscriptionConsumer against the real database, and end to end over the meeting WebSocket."""

import asyncio
import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.models import AudioSource, Meeting, Project, SpeakerRole, TranscriptSegment, UserProfile
from app.realtime.session import MeetingSession
from app.stt.base import Transcript, TranscriptionError, TranscriptionHints
from app.stt.consumer import TranscriptionConsumer
from app.stt.fake import FakeTranscriber
from tests.api.conftest import ALLOWED_ORIGIN, BASE_URL, REGISTRATION
from tests.realtime.audio_fixtures import frame as encoded_frame
from tests.stt.helpers import SILENCE, SPEECH, FrameFeed

pytestmark = pytest.mark.integration


class Emitted:
    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []

    async def __call__(self, event: dict[str, Any]) -> None:
        self.events.append(event)

    def of(self, kind: str) -> list[dict[str, Any]]:
        return [e for e in self.events if e["type"] == kind]


async def make_meeting(engine: AsyncEngine) -> uuid.UUID:
    async with AsyncSession(engine, expire_on_commit=False) as session:
        meeting = Meeting(
            project=Project(
                profile=UserProfile(
                    username="alice",
                    password_hash="x",
                    full_name="A",
                    technical_skills=[{"name": "Python"}],
                    communication_style={"language": "en"},
                ),
                name="Ledger",
                technologies=["Kafka", "FastAPI", "kafka"],
            )
        )
        session.add(meeting)
        await session.commit()
        return meeting.id


async def feed(consumer: TranscriptionConsumer, frames: list) -> None:  # type: ignore[type-arg]
    for f in frames:
        await consumer.on_audio(f)


@pytest.fixture
def factory(engine: AsyncEngine, clean_db: None) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


async def test_speech_becomes_persisted_final_segments(
    engine: AsyncEngine, factory: async_sessionmaker[AsyncSession]
) -> None:
    meeting_id = await make_meeting(engine)
    emitted = Emitted()

    class ByDuration(FakeTranscriber):
        """Text keyed by utterance length: the two sources' workers run concurrently by design,
        so call order across sources isn't deterministic."""

        async def transcribe(self, pcm: bytes, hints: TranscriptionHints) -> Transcript:
            self.calls.append((len(pcm), hints))
            seconds = len(pcm) / 32_000
            text = "How did you design the ledger?" if seconds > 1.5 else "I used double-entry."
            return Transcript(text, hints.language)

    stt = ByDuration()
    consumer = TranscriptionConsumer(meeting_id, emitted, stt, factory, partials=False)
    await consumer.on_start(meeting_id, [AudioSource.TAB, AudioSource.MICROPHONE])

    tab, mic = FrameFeed(AudioSource.TAB), FrameFeed(AudioSource.MICROPHONE)
    await feed(consumer, tab.frames(SPEECH, 15) + tab.frames(SILENCE, 10))
    mic.seq = 30  # the user answers afterwards
    await feed(consumer, mic.frames(SPEECH, 10) + mic.frames(SILENCE, 10))
    await consumer.on_stop(ended=True)

    finals = sorted(emitted.of("transcript_final"), key=lambda f: f["segment"]["start_ms"])
    assert [(f["segment"]["speaker_role"], f["segment"]["text"]) for f in finals] == [
        ("interviewer", "How did you design the ledger?"),
        ("user", "I used double-entry."),
    ]
    assert sorted(f["segment"]["sequence"] for f in finals) == [0, 1]
    speech = emitted.of("speech")
    assert [(e["source"], e["speaking"]) for e in speech] == [
        ("tab", True),
        ("tab", False),
        ("microphone", True),
        ("microphone", False),
    ]

    async with factory() as db:
        rows = (
            await db.scalars(select(TranscriptSegment).order_by(TranscriptSegment.sequence))
        ).all()
    assert [(r.source, r.speaker_role, r.start_ms, r.end_ms) for r in rows] == [
        (AudioSource.TAB, SpeakerRole.INTERVIEWER, 0, 1_700),
        # Mic audio starts with speech at 3000 ms (no earlier silence, so no pre-roll).
        (AudioSource.MICROPHONE, SpeakerRole.USER, 3_000, 4_200),
    ]
    # Hints come from the profile and project, de-duplicated.
    hints = stt.calls[0][1]
    assert hints.language == "en"
    assert list(hints.vocabulary) == ["Ledger", "Kafka", "FastAPI", "Python"]


async def test_listener_gets_the_time_speech_ended(
    engine: AsyncEngine, factory: async_sessionmaker[AsyncSession]
) -> None:
    meeting_id = await make_meeting(engine)
    now = [100.0]

    class Listener:
        def __init__(self) -> None:
            self.finals: list[tuple[str, float | None]] = []

        async def on_speech(self, source: AudioSource, speaking: bool) -> None:
            return None

        async def on_final(
            self, segment: TranscriptSegment, *, speech_ended_at: float | None = None
        ) -> None:
            self.finals.append((segment.text, speech_ended_at))

    class Slow(FakeTranscriber):
        async def transcribe(self, pcm: bytes, hints: TranscriptionHints) -> Transcript:
            now[0] += 1.2  # transcription takes time after the speech ended
            return Transcript("How did you design it?", None)

    listener = Listener()
    consumer = TranscriptionConsumer(
        meeting_id,
        Emitted(),
        Slow(),
        factory,
        partials=False,
        listener=listener,
        clock=lambda: now[0],
    )
    await consumer.on_start(meeting_id, [AudioSource.TAB])
    tab = FrameFeed(AudioSource.TAB)
    await feed(consumer, tab.frames(SPEECH, 10) + tab.frames(SILENCE, 10))
    await consumer.on_stop(ended=True)
    # Stamped when the VAD ended the utterance, before transcription ran.
    assert listener.finals == [("How did you design it?", 100.0)]


async def test_partials_then_final(
    engine: AsyncEngine, factory: async_sessionmaker[AsyncSession]
) -> None:
    meeting_id = await make_meeting(engine)
    emitted = Emitted()
    consumer = TranscriptionConsumer(meeting_id, emitted, FakeTranscriber(), factory)
    await consumer.on_start(meeting_id, [AudioSource.TAB])
    tab = FrameFeed(AudioSource.TAB)
    await feed(consumer, tab.frames(SPEECH, 25))
    await asyncio.sleep(0.05)  # let the partial task run
    await feed(consumer, tab.frames(SILENCE, 10))
    await consumer.on_stop(ended=True)

    partial = emitted.of("transcript_partial")
    assert (
        partial
        and partial[0]["utterance_id"] == "tab-1"
        and partial[0]["speaker_role"] == "interviewer"
    )
    assert emitted.of("transcript_final")[0]["utterance_id"] == "tab-1"


class Gated(FakeTranscriber):
    """Each call waits for the test to release it, so timing is under the test's control."""

    def __init__(self) -> None:
        super().__init__()
        self.release = asyncio.Event()
        self.pcms: list[bytes] = []

    async def transcribe(self, pcm: bytes, hints: TranscriptionHints) -> Transcript:
        self.pcms.append(pcm)
        await self.release.wait()
        return Transcript(f"utterance of {len(pcm)} bytes", hints.language)


async def test_transcription_starts_at_the_pause_and_becomes_the_final(
    engine: AsyncEngine, factory: async_sessionmaker[AsyncSession]
) -> None:
    meeting_id = await make_meeting(engine)
    emitted = Emitted()
    stt = Gated()
    consumer = TranscriptionConsumer(meeting_id, emitted, stt, factory, partials=False)
    await consumer.on_start(meeting_id, [AudioSource.TAB])
    tab = FrameFeed(AudioSource.TAB)

    await feed(consumer, tab.frames(SPEECH, 15) + tab.frames(SILENCE, 3))
    await asyncio.sleep(0.01)
    assert len(stt.pcms) == 1  # started at the pause, before the utterance ended
    await feed(consumer, tab.frames(SILENCE, 7))  # ...and it did end, with the same audio
    stt.release.set()
    await consumer.on_stop(ended=True)

    assert len(stt.pcms) == 1  # reused: not transcribed twice
    [final] = emitted.of("transcript_final")
    assert final["segment"]["text"] == f"utterance of {len(stt.pcms[0])} bytes"


async def test_speaking_again_after_a_pause_transcribes_the_whole_utterance(
    engine: AsyncEngine, factory: async_sessionmaker[AsyncSession]
) -> None:
    meeting_id = await make_meeting(engine)
    emitted = Emitted()
    stt = Gated()
    stt.release.set()
    consumer = TranscriptionConsumer(meeting_id, emitted, stt, factory, partials=False)
    await consumer.on_start(meeting_id, [AudioSource.TAB])
    tab = FrameFeed(AudioSource.TAB)

    await feed(consumer, tab.frames(SPEECH, 10) + tab.frames(SILENCE, 4))
    await feed(consumer, tab.frames(SPEECH, 10) + tab.frames(SILENCE, 10))
    await consumer.on_stop(ended=True)

    [final] = emitted.of("transcript_final")
    longest = max(len(p) for p in stt.pcms)
    assert final["segment"]["text"] == f"utterance of {longest} bytes"
    assert final["segment"]["end_ms"] - final["segment"]["start_ms"] == longest // 32


async def test_a_failed_early_transcription_is_retried_for_the_final(
    engine: AsyncEngine, factory: async_sessionmaker[AsyncSession]
) -> None:
    class FailFirst(FakeTranscriber):
        def __init__(self) -> None:
            super().__init__()
            self.count = 0

        async def transcribe(self, pcm: bytes, hints: TranscriptionHints) -> Transcript:
            self.count += 1
            if self.count == 1:
                raise TranscriptionError("STT unavailable")
            return Transcript("How did you design the ledger?", hints.language)

    meeting_id = await make_meeting(engine)
    emitted = Emitted()
    stt = FailFirst()
    consumer = TranscriptionConsumer(meeting_id, emitted, stt, factory, partials=False)
    await consumer.on_start(meeting_id, [AudioSource.TAB])
    tab = FrameFeed(AudioSource.TAB)
    await feed(consumer, tab.frames(SPEECH, 15) + tab.frames(SILENCE, 10))
    await consumer.on_stop(ended=True)
    assert stt.count == 2
    assert emitted.of("transcript_final")[0]["segment"]["text"] == "How did you design the ledger?"
    assert emitted.of("error") == []


async def test_empty_or_failed_transcripts_are_discarded(
    engine: AsyncEngine, factory: async_sessionmaker[AsyncSession]
) -> None:
    class Flaky:
        model_id = "flaky"

        def __init__(self) -> None:
            self.n = 0

        async def transcribe(self, pcm: bytes, hints: TranscriptionHints) -> Transcript:
            self.n += 1
            if self.n == 1:
                return Transcript("")
            raise TranscriptionError("Transcription failed (HTTP 503).")

    meeting_id = await make_meeting(engine)
    emitted = Emitted()
    consumer = TranscriptionConsumer(meeting_id, emitted, Flaky(), factory, partials=False)
    await consumer.on_start(meeting_id, [AudioSource.TAB])
    tab = FrameFeed(AudioSource.TAB)
    for _ in range(3):
        await feed(consumer, tab.frames(SPEECH, 10) + tab.frames(SILENCE, 10))
    await consumer.on_stop(ended=True)

    assert len(emitted.of("transcript_discard")) == 3
    assert emitted.of("transcript_final") == []
    errors = emitted.of("error")
    assert len(errors) == 1  # throttled
    assert errors[0]["code"] == "transcription_failed"


async def test_a_failed_save_loses_one_utterance_not_the_worker(
    engine: AsyncEngine, factory: async_sessionmaker[AsyncSession]
) -> None:
    meeting_id = await make_meeting(engine)
    emitted = Emitted()
    consumer = TranscriptionConsumer(
        meeting_id, emitted, FakeTranscriber(), factory, partials=False
    )
    await consumer.on_start(meeting_id, [AudioSource.TAB])
    persist, calls = consumer._persist, 0

    async def flaky_persist(*args: Any, **kwargs: Any) -> TranscriptSegment:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise ConnectionError("connection lost")
        return await persist(*args, **kwargs)

    consumer._persist = flaky_persist  # type: ignore[method-assign]
    tab = FrameFeed(AudioSource.TAB)
    for _ in range(2):
        await feed(consumer, tab.frames(SPEECH, 10) + tab.frames(SILENCE, 10))
    await consumer.on_stop(ended=True)

    assert len(emitted.of("transcript_discard")) == 1
    assert len(emitted.of("transcript_final")) == 1  # the worker survived the first failure
    assert [e["code"] for e in emitted.of("error")] == ["transcription_failed"]


async def test_stop_flushes_speech_in_progress_and_sequence_continues(
    engine: AsyncEngine, factory: async_sessionmaker[AsyncSession]
) -> None:
    meeting_id = await make_meeting(engine)
    first = TranscriptionConsumer(meeting_id, Emitted(), FakeTranscriber(), factory, partials=False)
    await first.on_start(meeting_id, [AudioSource.TAB])
    await feed(first, FrameFeed(AudioSource.TAB).frames(SPEECH, 10))  # no trailing silence
    await first.on_stop(ended=False)  # connection dropped mid-sentence

    # A reconnect continues the sequence after what's already stored.
    emitted = Emitted()
    second = TranscriptionConsumer(meeting_id, emitted, FakeTranscriber(), factory, partials=False)
    await second.on_start(meeting_id, [AudioSource.TAB])
    await feed(
        second, FrameFeed(AudioSource.TAB).frames(SPEECH, 10) + FrameFeed().frames(SILENCE, 10)
    )
    await second.on_stop(ended=True)
    assert [f["segment"]["sequence"] for f in emitted.of("transcript_final")] == [1]


async def test_muting_a_source_ends_its_utterance(
    engine: AsyncEngine, factory: async_sessionmaker[AsyncSession]
) -> None:
    meeting_id = await make_meeting(engine)
    emitted = Emitted()
    consumer = TranscriptionConsumer(
        meeting_id, emitted, FakeTranscriber(), factory, partials=False
    )
    await consumer.on_start(meeting_id, [AudioSource.MICROPHONE])
    await feed(consumer, FrameFeed(AudioSource.MICROPHONE).frames(SPEECH, 10))
    await consumer.on_source_state(AudioSource.MICROPHONE, "muted")
    await consumer.on_stop(ended=True)
    assert len(emitted.of("transcript_final")) == 1


# ------------------------------------------------------------------ over the real WebSocket


@pytest.fixture
def http(app: FastAPI, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setattr(MeetingSession, "STATS_INTERVAL_S", 60)  # keep the event stream quiet
    with TestClient(app, base_url=BASE_URL) as client:
        assert client.post("/api/v1/auth/register", json=REGISTRATION).status_code == 201
        yield client


def test_live_transcript_over_websocket(http: TestClient) -> None:
    project = http.post("/api/v1/projects", json={"name": "Ledger"}).json()
    meeting_id = http.post(f"/api/v1/projects/{project['id']}/meetings", json={}).json()["id"]
    ticket = http.post("/api/v1/auth/ws-ticket").json()["ticket"]

    with http.websocket_connect(
        f"/api/v1/ws/meetings/{meeting_id}?ticket={ticket}", headers={"origin": ALLOWED_ORIGIN}
    ) as ws:
        ws.send_json({"type": "start", "sources": ["tab"]})
        assert ws.receive_json()["type"] == "ready"
        for seq in range(15):
            ws.send_bytes(encoded_frame(AudioSource.TAB, seq, SPEECH))
        for seq in range(15, 25):
            ws.send_bytes(encoded_frame(AudioSource.TAB, seq, SILENCE))
        final = None
        for _ in range(50):
            event = ws.receive_json()
            if event["type"] == "transcript_final":
                final = event
                break
        assert final is not None
        assert final["segment"]["text"] == "[speech 1.7s]"  # fake STT describes the audio
        assert final["segment"]["speaker_role"] == "interviewer"
        ws.send_json({"type": "stop"})

    transcript = http.get(f"/api/v1/meetings/{meeting_id}/transcript").json()
    assert [s["text"] for s in transcript] == ["[speech 1.7s]"]
    assert transcript[0]["source"] == "tab" and transcript[0]["start_ms"] == 0
