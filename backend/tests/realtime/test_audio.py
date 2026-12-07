import pytest

from app.models import AudioSource
from app.realtime.audio import SILENCE_DBFS, SourceTracker, TokenBucket, rms_dbfs
from app.realtime.protocol import AudioFrame, CloseCode, ProtocolError
from app.realtime.registry import HandedOver, SessionRegistry, Superseded
from tests.realtime.audio_fixtures import FRAME_SAMPLES, tone


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def mic(seq: int, pcm: bytes | None = None) -> AudioFrame:
    return AudioFrame(AudioSource.MICROPHONE, seq, seq * 100, tone() if pcm is None else pcm)


def test_rms_dbfs() -> None:
    assert rms_dbfs(b"\x00\x00" * 100) == SILENCE_DBFS
    assert rms_dbfs(b"") == SILENCE_DBFS
    full = rms_dbfs(tone(amplitude=1.0))
    half = rms_dbfs(tone(amplitude=0.5))
    assert full == pytest.approx(-3.0, abs=0.1)  # sine RMS = peak / sqrt(2)
    assert full - half == pytest.approx(6.0, abs=0.1)


def test_token_bucket() -> None:
    clock = Clock()
    bucket = TokenBucket(rate=10, capacity=20, clock=clock)
    assert bucket.take(20)
    assert not bucket.take(1)
    clock.now += 1
    assert bucket.take(10)
    assert not bucket.take(1)


def test_tracker_counts_frames_gaps_and_reordering() -> None:
    clock = Clock()
    tracker = SourceTracker(AudioSource.MICROPHONE, clock=clock)
    for seq in (0, 1, 5, 3, 6):
        clock.now += 0.1
        tracker.record(mic(seq))
    snap = tracker.snapshot()
    assert snap["frames"] == 5
    assert snap["gaps"] == 3  # 2, 3, 4 missing when 5 arrived
    assert snap["out_of_order"] == 1  # 3 arrived late
    assert snap["seconds"] == pytest.approx(0.5)
    assert snap["level_dbfs"] == pytest.approx(-9.0, abs=0.2)
    assert snap["receiving"] is True
    clock.now += 3
    assert tracker.snapshot()["receiving"] is False


def test_tracker_rate_limits_faster_than_realtime() -> None:
    clock = Clock()
    tracker = SourceTracker(AudioSource.MICROPHONE, clock=clock)
    big = tone(samples=16_000)  # 1 s per frame
    for seq in range(4):  # 4 s burst allowed
        tracker.record(mic(seq, big))
    with pytest.raises(ProtocolError) as exc:
        tracker.record(mic(4, big))
    assert exc.value.code == CloseCode.RATE_LIMITED


def test_tracker_allows_realtime_indefinitely() -> None:
    clock = Clock()
    tracker = SourceTracker(AudioSource.MICROPHONE, clock=clock)
    for seq in range(600):  # one minute of 100 ms frames
        clock.now += 0.1
        tracker.record(mic(seq, tone(FRAME_SAMPLES)))


class FakeSession:
    _orders = iter(range(1, 1_000))

    def __init__(self) -> None:
        self.order = next(self._orders)
        self.replaced = False
        self.ended = False
        self.adopted: list[HandedOver] = []

    async def adopt(self, items: list[HandedOver]) -> None:
        self.adopted.extend(items)

    async def replace(self) -> None:
        self.replaced = True

    async def end_remotely(self) -> None:
        self.ended = True


async def test_registry_replaces_previous_session() -> None:
    import uuid

    registry, meeting = SessionRegistry(), uuid.uuid4()
    first, second = FakeSession(), FakeSession()
    await registry.claim(meeting, first)
    await registry.claim(meeting, second)
    assert first.replaced and not second.replaced
    registry.release(meeting, first)  # stale release is ignored
    assert registry.is_active(meeting)
    await registry.end(meeting)
    assert second.ended
    registry.release(meeting, second)
    assert not registry.is_active(meeting)
    await registry.end(meeting)  # no session: no-op


async def test_registry_keeps_the_newer_connection_when_an_older_one_claims_late() -> None:
    import uuid

    registry, meeting = SessionRegistry(), uuid.uuid4()
    slow, fresh = FakeSession(), FakeSession()  # slow arrived first but finished starting last
    await registry.claim(meeting, fresh)
    with pytest.raises(Superseded):
        await registry.claim(meeting, slow)
    assert not fresh.replaced
    await registry.end(meeting)
    assert fresh.ended


async def test_registry_hands_unanswered_turns_to_the_next_connection() -> None:
    import uuid

    clock = Clock()
    registry, meeting = SessionRegistry(clock=clock), uuid.uuid4()
    # Nobody connected: kept until someone does.
    await registry.hand_over(meeting, "q1", 5.0)
    nxt = FakeSession()
    await registry.claim(meeting, nxt)
    assert [(h.segment, h.speech_ended_at) for h in nxt.adopted] == [("q1", 5.0)]
    # A connection is live: delivered straight away.
    await registry.hand_over(meeting, "q2")
    assert [h.segment for h in nxt.adopted] == ["q1", "q2"]

    # Too old by the time anyone comes back: dropped.
    registry.release(meeting, nxt)
    await registry.hand_over(meeting, "stale")
    clock.now += SessionRegistry.HANDOVER_MAX_AGE_S + 1
    late = FakeSession()
    await registry.claim(meeting, late)
    assert late.adopted == []

    # The meeting ended: nothing carried over.
    registry.release(meeting, late)
    await registry.hand_over(meeting, "q3")
    registry.forget(meeting)
    last = FakeSession()
    await registry.claim(meeting, last)
    assert last.adopted == []
