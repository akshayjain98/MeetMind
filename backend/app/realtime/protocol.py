"""Meeting WebSocket protocol (version 1).

Client → server
  * Binary audio frame (little-endian):
        offset 0  u8   protocol version (1)
        offset 1  u8   source: 0 = microphone, 1 = tab
        offset 2  u16  flags (reserved, 0)
        offset 4  u32  sequence number, per source, starting at 0
        offset 8  u32  capture timestamp, ms since the client started capturing
        offset 12 ...  PCM16LE mono samples at 16 kHz
  * JSON text messages: ``start``, ``source_state``, ``stop``, ``ping``, ``answer_cancel``,
    ``answer_now``, ``answer_redo``, ``ask`` (see ClientMessage).

Server → client: JSON events ``ready``, ``audio_stats``, ``pong``, ``error``, ``meeting_ended``.

Close codes (4xxx are application-specific):
  1000 normal, 1008 policy (auth/origin), 4400 protocol error, 4404 meeting not found,
  4408 idle timeout, 4409 replaced by a newer connection, 4410 meeting already ended,
  4429 audio rate limit exceeded.
"""

import struct
import uuid
from dataclasses import dataclass
from enum import IntEnum
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    TypeAdapter,
    field_validator,
)

from app.models import AudioSource

PROTOCOL_VERSION = 1
SAMPLE_RATE = 16_000
BYTES_PER_SAMPLE = 2
FRAME_HEADER = struct.Struct("<BBHII")
MAX_FRAME_PAYLOAD_BYTES = SAMPLE_RATE * BYTES_PER_SAMPLE  # 1 s of audio
MAX_TEXT_MESSAGE_BYTES = 4_096

SOURCE_BY_CODE = {0: AudioSource.MICROPHONE, 1: AudioSource.TAB}
CODE_BY_SOURCE = {v: k for k, v in SOURCE_BY_CODE.items()}


class CloseCode(IntEnum):
    NORMAL = 1000
    POLICY = 1008
    PROTOCOL_ERROR = 4400
    NOT_FOUND = 4404
    IDLE_TIMEOUT = 4408
    REPLACED = 4409
    MEETING_ENDED = 4410
    RATE_LIMITED = 4429


class ProtocolError(Exception):
    def __init__(self, message: str, code: CloseCode = CloseCode.PROTOCOL_ERROR) -> None:
        super().__init__(message)
        self.message = message
        self.code = code


@dataclass(frozen=True, slots=True)
class AudioFrame:
    source: AudioSource
    seq: int
    timestamp_ms: int
    pcm: bytes  # PCM16LE mono @ 16 kHz

    @property
    def samples(self) -> int:
        return len(self.pcm) // BYTES_PER_SAMPLE

    @property
    def duration_ms(self) -> float:
        return self.samples * 1000 / SAMPLE_RATE


def decode_audio_frame(data: bytes) -> AudioFrame:
    if len(data) < FRAME_HEADER.size:
        raise ProtocolError("Audio frame shorter than its header.")
    version, source_code, _flags, seq, timestamp_ms = FRAME_HEADER.unpack_from(data)
    if version != PROTOCOL_VERSION:
        raise ProtocolError(f"Unsupported audio frame version {version}.")
    source = SOURCE_BY_CODE.get(source_code)
    if source is None:
        raise ProtocolError(f"Unknown audio source code {source_code}.")
    payload = data[FRAME_HEADER.size :]
    if not payload:
        raise ProtocolError("Audio frame has no samples.")
    if len(payload) % BYTES_PER_SAMPLE:
        raise ProtocolError("Audio payload must be whole 16-bit samples.")
    if len(payload) > MAX_FRAME_PAYLOAD_BYTES:
        raise ProtocolError("Audio frame too large (max 1 s).")
    return AudioFrame(source=source, seq=seq, timestamp_ms=timestamp_ms, pcm=payload)


def encode_audio_frame(frame: AudioFrame) -> bytes:
    """Used by tests and tools; the browser has its own encoder."""
    header = FRAME_HEADER.pack(
        PROTOCOL_VERSION, CODE_BY_SOURCE[frame.source], 0, frame.seq, frame.timestamp_ms
    )
    return header + frame.pcm


class _Message(BaseModel):
    model_config = ConfigDict(extra="forbid")


class StartMessage(_Message):
    type: Literal["start"]
    protocol: Literal[1] = 1
    sample_rate: Literal[16_000] = 16_000
    sources: list[AudioSource] = Field(min_length=1, max_length=2)

    @field_validator("sources")
    @classmethod
    def _unique(cls, sources: list[AudioSource]) -> list[AudioSource]:
        if len(set(sources)) != len(sources):
            raise ValueError("duplicate source")
        return sources


SourceState = Literal["active", "muted", "ended"]


class SourceStateMessage(_Message):
    type: Literal["source_state"]
    source: AudioSource
    state: SourceState


class StopMessage(_Message):
    type: Literal["stop"]


class PingMessage(_Message):
    type: Literal["ping"]


class AnswerCancelMessage(_Message):
    """Stop generating a suggested answer (the user dismissed it)."""

    type: Literal["answer_cancel"]
    answer_id: uuid.UUID


class AnswerNowMessage(_Message):
    """Answer the interviewer's latest turn now, even if it wasn't recognised as a question."""

    type: Literal["answer_now"]


class AnswerRedoMessage(_Message):
    """Answer the same question again, shorter or longer."""

    type: Literal["answer_redo"]
    answer_id: uuid.UUID
    length: Literal["shorter", "longer"]


class AskMessage(_Message):
    """A quick lookup the user typed during the meeting ("p99 latency?")."""

    type: Literal["ask"]
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=500)]


# Messages about suggested answers: the session hands them to its consumers.
AnswerControlMessage = AnswerCancelMessage | AnswerNowMessage | AnswerRedoMessage | AskMessage

AnyClientMessage = (
    StartMessage | SourceStateMessage | StopMessage | PingMessage | AnswerControlMessage
)
ClientMessage = Annotated[AnyClientMessage, Field(discriminator="type")]
_client_message: TypeAdapter[AnyClientMessage] = TypeAdapter(ClientMessage)


def parse_client_message(text: str) -> AnyClientMessage:
    if len(text.encode()) > MAX_TEXT_MESSAGE_BYTES:
        raise ProtocolError("Control message too large.")
    try:
        return _client_message.validate_json(text)
    except ValueError as exc:
        raise ProtocolError("Invalid control message.") from exc
