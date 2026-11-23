import io
import wave
from typing import Any

import pytest
from google.genai import errors as genai_errors

from app.stt.base import TranscriptionError, TranscriptionHints
from app.stt.gemini import GeminiTranscriber, build_instruction, clean_transcript, pcm_to_wav


class Response:
    def __init__(self, text: str | None) -> None:
        self.text = text


class FakeModels:
    def __init__(self, outcomes: list[Any]) -> None:
        self.outcomes = outcomes
        self.calls: list[dict[str, Any]] = []

    async def generate_content(self, *, model: str, contents: list[Any], config: Any) -> Response:
        self.calls.append({"model": model, "contents": contents, "config": config})
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return Response(outcome)


def transcriber(*outcomes: Any) -> tuple[GeminiTranscriber, FakeModels]:
    models = FakeModels(list(outcomes))
    client = type("C", (), {"aio": type("A", (), {"models": models})()})()
    return GeminiTranscriber(api_key=None, model="gemini-x", client=client), models


def api_error(code: int, message: str = "nope") -> genai_errors.APIError:
    return genai_errors.APIError(code, {"error": {"message": message, "status": "X"}})


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch: pytest.MonkeyPatch) -> None:
    async def instant(_: float) -> None:
        return None

    monkeypatch.setattr("app.stt.gemini.asyncio.sleep", instant)


def test_pcm_to_wav() -> None:
    data = pcm_to_wav(b"\x01\x00" * 160)
    with wave.open(io.BytesIO(data)) as wav:
        assert (wav.getnchannels(), wav.getsampwidth(), wav.getframerate(), wav.getnframes()) == (
            1,
            2,
            16_000,
            160,
        )


def test_instruction_includes_hints() -> None:
    text = build_instruction(TranscriptionHints(language="de", vocabulary=["Kafka", "FastAPI"]))
    assert "verbatim" in text
    assert "'de'" in text
    assert "Kafka, FastAPI" in text
    assert "language" not in build_instruction(TranscriptionHints()).split("\n")[-1]


@pytest.mark.parametrize(
    ("raw", "clean"),
    [
        ("  How did you scale it?  ", "How did you scale it?"),
        ('"Quoted answer."', "Quoted answer."),
        ("[no speech]", ""),
        ("(silence)", ""),
        (None, ""),
    ],
)
def test_clean_transcript(raw: str | None, clean: str) -> None:
    assert clean_transcript(raw) == clean


async def test_transcribe_sends_wav_and_config() -> None:
    stt, models = transcriber("Tell me about Kafka.")
    result = await stt.transcribe(b"\x00\x00" * 16_000, TranscriptionHints(language="en"))
    assert result.text == "Tell me about Kafka." and result.language == "en"
    call = models.calls[0]
    assert call["model"] == "gemini-x"
    audio = call["contents"][0]
    assert audio.inline_data.mime_type == "audio/wav" and audio.inline_data.data.startswith(b"RIFF")
    assert call["config"].temperature == 0.0
    assert call["config"].thinking_config.thinking_budget == 0
    assert stt.model_id == "gemini:gemini-x"


async def test_retries_transient_errors() -> None:
    stt, models = transcriber(api_error(429), api_error(503), "ok")
    assert (await stt.transcribe(b"\x00\x00", TranscriptionHints())).text == "ok"
    assert len(models.calls) == 3


async def test_client_errors_are_not_retried() -> None:
    stt, models = transcriber(api_error(400))
    with pytest.raises(TranscriptionError, match="HTTP 400"):
        await stt.transcribe(b"\x00\x00", TranscriptionHints())
    assert len(models.calls) == 1


async def test_falls_back_when_model_rejects_thinking_config() -> None:
    stt, models = transcriber(api_error(400, "thinking_budget is not supported"), "ok", "ok2")
    assert (await stt.transcribe(b"\x00\x00", TranscriptionHints())).text == "ok"
    assert models.calls[1]["config"].thinking_config is None
    await stt.transcribe(b"\x00\x00", TranscriptionHints())
    assert models.calls[2]["config"].thinking_config is None  # remembered


async def test_missing_key() -> None:
    with pytest.raises(TranscriptionError, match="MEETMIND_GEMINI_API_KEY"):
        await GeminiTranscriber(api_key=None, model="m").transcribe(b"", TranscriptionHints())
