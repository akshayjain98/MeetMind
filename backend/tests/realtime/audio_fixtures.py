import math
import struct

from app.models import AudioSource
from app.realtime.protocol import AudioFrame, encode_audio_frame

FRAME_SAMPLES = 1600  # 100 ms at 16 kHz


def tone(samples: int = FRAME_SAMPLES, amplitude: float = 0.5, freq: float = 440.0) -> bytes:
    return b"".join(
        struct.pack("<h", int(amplitude * 32767 * math.sin(2 * math.pi * freq * i / 16_000)))
        for i in range(samples)
    )


def frame(
    source: AudioSource = AudioSource.MICROPHONE,
    seq: int = 0,
    pcm: bytes | None = None,
    timestamp_ms: int | None = None,
) -> bytes:
    return encode_audio_frame(
        AudioFrame(
            source=source,
            seq=seq,
            timestamp_ms=seq * 100 if timestamp_ms is None else timestamp_ms,
            pcm=tone() if pcm is None else pcm,
        )
    )
