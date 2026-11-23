"""Utterance transcription with a Gemini model (generate_content + inline WAV).

Chosen over the Live API: Gemini's live models are conversational and audio-only, so they would
generate (and bill) spoken replies we'd discard. A dedicated call per utterance has no side
effects, and our own VAD provides exact timestamps.
"""

import asyncio
import io
import re
import wave

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from app.core.logging import get_logger
from app.stt.base import Transcript, TranscriptionError, TranscriptionHints

logger = get_logger(__name__)

_RETRYABLE = {408, 429, 500, 502, 503, 504}
_NO_SPEECH = re.compile(r"^\W*(no (intelligible )?speech|silence|inaudible)\W*$", re.IGNORECASE)

SYSTEM_PROMPT = """You are a speech-to-text engine for a live technical interview.
Transcribe the audio verbatim, in the language that is spoken.
Output only the transcript text: no speaker labels, timestamps, quotes, notes or translation.
Do not answer, summarize or continue what is said.
If there is no intelligible speech, output nothing."""


def pcm_to_wav(pcm: bytes, sample_rate: int = 16_000) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(pcm)
    return buffer.getvalue()


def build_instruction(hints: TranscriptionHints) -> str:
    parts = [SYSTEM_PROMPT]
    if hints.language:
        parts.append(f"The speech is most likely in language '{hints.language}'.")
    if hints.vocabulary:
        terms = ", ".join(hints.vocabulary)
        parts.append(f"Spell these terms exactly like this when they are spoken: {terms}.")
    return "\n".join(parts)


def clean_transcript(text: str | None) -> str:
    cleaned = (text or "").strip().strip('"“”').strip()
    return "" if _NO_SPEECH.match(cleaned) else cleaned


class GeminiTranscriber:
    MAX_ATTEMPTS = 3
    TIMEOUT_S = 20.0

    def __init__(
        self, *, api_key: str | None, model: str, client: genai.Client | None = None
    ) -> None:
        self._model = model
        self._client = client or (genai.Client(api_key=api_key) if api_key else None)
        # Transcription doesn't benefit from "thinking", which only adds latency. If a model
        # rejects disabling it, we stop asking.
        self._disable_thinking = True

    @property
    def model_id(self) -> str:
        return f"gemini:{self._model}"

    async def transcribe(self, pcm: bytes, hints: TranscriptionHints) -> Transcript:
        if self._client is None:
            raise TranscriptionError(
                "Gemini API key not configured. Set MEETMIND_GEMINI_API_KEY in backend/.env."
            )
        contents: list[types.Part | str] = [
            types.Part.from_bytes(data=pcm_to_wav(pcm), mime_type="audio/wav"),
            "Transcribe this audio.",
        ]
        for attempt in range(1, self.MAX_ATTEMPTS + 1):
            try:
                async with asyncio.timeout(self.TIMEOUT_S):
                    response = await self._client.aio.models.generate_content(
                        model=self._model, contents=contents, config=self._config(hints)
                    )
                return Transcript(clean_transcript(response.text), hints.language)
            except genai_errors.APIError as exc:
                if exc.code == 400 and self._disable_thinking and "thinking" in str(exc).lower():
                    logger.info("stt_thinking_config_unsupported", model=self._model)
                    self._disable_thinking = False
                    continue
                retryable = exc.code in _RETRYABLE
                logger.warning("stt_request_failed", code=exc.code, attempt=attempt)
                if not retryable or attempt == self.MAX_ATTEMPTS:
                    raise TranscriptionError(f"Transcription failed (HTTP {exc.code}).") from exc
            except TimeoutError as exc:
                if attempt == self.MAX_ATTEMPTS:
                    raise TranscriptionError("Transcription timed out.") from exc
            except Exception as exc:  # network errors
                if attempt == self.MAX_ATTEMPTS:
                    raise TranscriptionError("Transcription service unreachable.") from exc
            await asyncio.sleep(0.5 * 2 ** (attempt - 1))
        raise TranscriptionError("Transcription failed.")  # pragma: no cover

    def _config(self, hints: TranscriptionHints) -> types.GenerateContentConfig:
        return types.GenerateContentConfig(
            system_instruction=build_instruction(hints),
            temperature=0.0,
            max_output_tokens=1_024,
            thinking_config=(
                types.ThinkingConfig(thinking_budget=0) if self._disable_thinking else None
            ),
        )
