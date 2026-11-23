"""Per-source audio bookkeeping and the consumer interface that STT plugs into (Milestone 7)."""

import math
import time
import uuid
from array import array
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from app.models import AudioSource
from app.realtime.protocol import (
    BYTES_PER_SAMPLE,
    SAMPLE_RATE,
    AudioFrame,
    CloseCode,
    ProtocolError,
    SourceState,
)

SILENCE_DBFS = -100.0


def rms_dbfs(pcm: bytes) -> float:
    """Loudness of a PCM16 chunk in dBFS (0 = full scale, -100 = silence)."""
    samples = array("h")
    samples.frombytes(pcm)
    if not samples:
        return SILENCE_DBFS
    mean_square = sum(s * s for s in samples) / len(samples)
    if mean_square == 0:
        return SILENCE_DBFS
    return max(SILENCE_DBFS, 20 * math.log10(math.sqrt(mean_square) / 32768))


class TokenBucket:
    """Allow bursts, but cap sustained throughput (bytes per second)."""

    def __init__(
        self, rate: float, capacity: float, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self._rate, self._capacity, self._clock = rate, capacity, clock
        self._tokens, self._last = capacity, clock()

    def take(self, amount: float) -> bool:
        now = self._clock()
        self._tokens = min(self._capacity, self._tokens + (now - self._last) * self._rate)
        self._last = now
        if amount > self._tokens:
            return False
        self._tokens -= amount
        return True


REALTIME_BYTES_PER_SEC = SAMPLE_RATE * BYTES_PER_SAMPLE


@dataclass
class SourceTracker:
    source: AudioSource
    clock: Callable[[], float] = time.monotonic
    state: SourceState = "active"
    frames: int = 0
    bytes: int = 0
    gaps: int = 0  # frames missing according to sequence numbers
    out_of_order: int = 0
    last_seq: int | None = None
    level_dbfs: float = SILENCE_DBFS
    last_frame_at: float | None = None
    bucket: TokenBucket = field(init=False)

    def __post_init__(self) -> None:
        # Sustained 2x real time, with bursts of 4 s (e.g. a client flushing after a stall).
        self.bucket = TokenBucket(
            rate=2 * REALTIME_BYTES_PER_SEC, capacity=4 * REALTIME_BYTES_PER_SEC, clock=self.clock
        )

    def record(self, frame: AudioFrame) -> None:
        if not self.bucket.take(len(frame.pcm)):
            raise ProtocolError("Audio arriving faster than real time.", CloseCode.RATE_LIMITED)
        if self.last_seq is not None:
            if frame.seq <= self.last_seq:
                self.out_of_order += 1
            elif frame.seq > self.last_seq + 1:
                self.gaps += frame.seq - self.last_seq - 1
        self.last_seq = frame.seq if self.last_seq is None else max(self.last_seq, frame.seq)
        self.frames += 1
        self.bytes += len(frame.pcm)
        self.level_dbfs = rms_dbfs(frame.pcm)
        self.last_frame_at = self.clock()
        if self.state == "ended":
            self.state = "active"

    def snapshot(self) -> dict[str, Any]:
        now = self.clock()
        return {
            "state": self.state,
            "frames": self.frames,
            "seconds": round(self.bytes / REALTIME_BYTES_PER_SEC, 2),
            "gaps": self.gaps,
            "out_of_order": self.out_of_order,
            "level_dbfs": round(self.level_dbfs, 1),
            "receiving": self.last_frame_at is not None and now - self.last_frame_at < 2.0,
        }


class AudioConsumer(Protocol):
    """Receives a live meeting's audio. Milestone 7 adds speech-to-text as a consumer."""

    async def on_start(self, meeting_id: uuid.UUID, sources: list[AudioSource]) -> None: ...
    async def on_audio(self, frame: AudioFrame) -> None: ...
    async def on_source_state(self, source: AudioSource, state: SourceState) -> None: ...
    async def on_stop(self, *, ended: bool) -> None: ...


EmitFn = Callable[[dict[str, Any]], Awaitable[None]]
"""Sends a JSON event to the meeting's client (no-op once the socket is closed)."""

AudioConsumerFactory = Callable[[uuid.UUID, EmitFn], list[AudioConsumer]]
