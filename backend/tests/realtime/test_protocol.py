import struct
import uuid

import pytest

from app.models import AudioSource
from app.realtime.protocol import (
    FRAME_HEADER,
    AnswerNowMessage,
    AnswerRedoMessage,
    AskMessage,
    CloseCode,
    PingMessage,
    ProtocolError,
    SourceStateMessage,
    StartMessage,
    decode_audio_frame,
    parse_client_message,
)
from tests.realtime.audio_fixtures import frame


def test_frame_round_trip() -> None:
    data = frame(AudioSource.TAB, seq=7, pcm=b"\x01\x00\x02\x00", timestamp_ms=700)
    assert len(data) == FRAME_HEADER.size + 4
    decoded = decode_audio_frame(data)
    assert (decoded.source, decoded.seq, decoded.timestamp_ms, decoded.pcm) == (
        AudioSource.TAB,
        7,
        700,
        b"\x01\x00\x02\x00",
    )
    assert decoded.samples == 2
    assert decoded.duration_ms == pytest.approx(0.125)


def test_header_layout_is_little_endian_and_stable() -> None:
    # Pinned so the TypeScript encoder (frontend/src/features/meeting/audio/frame.ts) stays
    # byte-compatible.
    assert frame(AudioSource.TAB, seq=1, pcm=b"\x00\x00", timestamp_ms=2).hex() == (
        "0101000001000000020000000000"
    )


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"\x01\x00", "shorter than its header"),
        (struct.pack("<BBHII", 2, 0, 0, 0, 0) + b"\x00\x00", "version"),
        (struct.pack("<BBHII", 1, 9, 0, 0, 0) + b"\x00\x00", "source code"),
        (struct.pack("<BBHII", 1, 0, 0, 0, 0), "no samples"),
        (struct.pack("<BBHII", 1, 0, 0, 0, 0) + b"\x00", "whole 16-bit"),
        (struct.pack("<BBHII", 1, 0, 0, 0, 0) + b"\x00" * 32_002, "too large"),
    ],
)
def test_bad_frames(data: bytes, message: str) -> None:
    with pytest.raises(ProtocolError, match=message) as exc:
        decode_audio_frame(data)
    assert exc.value.code == CloseCode.PROTOCOL_ERROR


def test_parse_control_messages() -> None:
    start = parse_client_message('{"type":"start","sources":["microphone","tab"]}')
    assert isinstance(start, StartMessage) and start.sources == [
        AudioSource.MICROPHONE,
        AudioSource.TAB,
    ]
    assert isinstance(parse_client_message('{"type":"ping"}'), PingMessage)
    state = parse_client_message('{"type":"source_state","source":"tab","state":"ended"}')
    assert isinstance(state, SourceStateMessage) and state.state == "ended"
    assert isinstance(parse_client_message('{"type":"answer_now"}'), AnswerNowMessage)
    answer_id = uuid.uuid4()
    redo = parse_client_message(
        f'{{"type":"answer_redo","answer_id":"{answer_id}","length":"shorter"}}'
    )
    assert isinstance(redo, AnswerRedoMessage)
    assert redo.answer_id == answer_id and redo.length == "shorter"
    ask = parse_client_message('{"type":"ask","text":"  p99 latency? "}')
    assert isinstance(ask, AskMessage) and ask.text == "p99 latency?"


@pytest.mark.parametrize(
    "text",
    [
        "not json",
        '{"type":"dance"}',
        '{"type":"start","sources":[]}',
        '{"type":"start","sources":["microphone","microphone"]}',
        '{"type":"start","sources":["speaker"]}',
        '{"type":"start","sources":["tab"],"sample_rate":48000}',
        '{"type":"ping","extra":1}',
        '{"type":"answer_redo","answer_id":"not-a-uuid","length":"shorter"}',
        '{"type":"ask","text":" "}',
        '{"type":"ask","text":"' + "x" * 501 + '"}',
        '{"type":"answer_redo","answer_id":"' + str(uuid.uuid4()) + '","length":"huge"}',
        '{"type":"ping","pad":"' + "x" * 5000 + '"}',
    ],
)
def test_invalid_control_messages(text: str) -> None:
    with pytest.raises(ProtocolError):
        parse_client_message(text)
