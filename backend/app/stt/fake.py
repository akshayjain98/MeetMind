from app.stt.base import Transcript, TranscriptionHints


class FakeTranscriber:
    """Deterministic stand-in: describes the audio instead of transcribing it.

    Used by tests and e2e (no API key, stable output). Not a transcriber.
    """

    def __init__(self, scripted: list[str] | None = None) -> None:
        self._scripted = list(scripted or [])
        self.calls: list[tuple[int, TranscriptionHints]] = []

    @property
    def model_id(self) -> str:
        return "fake:v1"

    async def transcribe(self, pcm: bytes, hints: TranscriptionHints) -> Transcript:
        self.calls.append((len(pcm), hints))
        if self._scripted:
            return Transcript(self._scripted.pop(0), hints.language)
        seconds = len(pcm) / 32_000
        return Transcript(f"[speech {seconds:.1f}s]", hints.language)
