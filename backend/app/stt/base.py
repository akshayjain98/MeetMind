from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol


class TranscriptionError(Exception):
    """Transcription failed. The message is safe to show to users."""


@dataclass(frozen=True)
class TranscriptionHints:
    language: str | None = None  # BCP-47, e.g. "en"
    vocabulary: Sequence[str] = ()  # project/skill terms to spell exactly


@dataclass(frozen=True)
class Transcript:
    text: str  # "" when there was no intelligible speech
    language: str | None = None


class Transcriber(Protocol):
    """Transcribes one utterance of PCM16LE mono 16 kHz audio."""

    @property
    def model_id(self) -> str: ...

    async def transcribe(self, pcm: bytes, hints: TranscriptionHints) -> Transcript: ...
