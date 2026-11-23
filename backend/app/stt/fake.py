from app.stt.base import Transcript, TranscriptionHints


class FakeTranscriber:
    """Deterministic stand-in: describes the audio instead of transcribing it.

    Used by tests and e2e (no API key, stable output). Not a transcriber.
    """

    def __init__(self, scripted: list[str] | None = None, *, cycle: bool = False) -> None:
        self._scripted = list(scripted or [])
        self._cycle = cycle
        self._index = 0
        self.calls: list[tuple[int, TranscriptionHints]] = []

    @property
    def model_id(self) -> str:
        return "fake:v1"

    async def transcribe(self, pcm: bytes, hints: TranscriptionHints) -> Transcript:
        self.calls.append((len(pcm), hints))
        if self._scripted and self._cycle:
            text = self._scripted[self._index % len(self._scripted)]
            self._index += 1
            return Transcript(text, hints.language)
        if self._scripted:
            return Transcript(self._scripted.pop(0), hints.language)
        seconds = len(pcm) / 32_000
        return Transcript(f"[speech {seconds:.1f}s]", hints.language)
