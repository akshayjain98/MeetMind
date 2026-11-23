import random
import struct

from app.models import AudioSource
from app.realtime.protocol import AudioFrame
from tests.realtime.audio_fixtures import FRAME_SAMPLES, tone


def noise(amplitude: float, seed: int = 0) -> bytes:
    rng = random.Random(seed)
    return b"".join(
        struct.pack("<h", int(rng.uniform(-amplitude, amplitude) * 32767))
        for _ in range(FRAME_SAMPLES)
    )


SILENCE = b"\x00\x00" * FRAME_SAMPLES
SPEECH = tone(amplitude=0.3)


class FrameFeed:
    """Produces consecutive 100 ms frames for one source with a running timestamp."""

    def __init__(self, source: AudioSource = AudioSource.TAB) -> None:
        self.source = source
        self.seq = 0

    def frames(self, pcm: bytes, count: int) -> list[AudioFrame]:
        out = []
        for _ in range(count):
            out.append(AudioFrame(self.source, self.seq, self.seq * 100, pcm))
            self.seq += 1
        return out
