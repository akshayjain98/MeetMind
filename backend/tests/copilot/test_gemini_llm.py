from typing import Any

import pytest
from google.genai import errors as genai_errors

from app.copilot.prompts import Detection
from app.providers.llm import LLMError
from app.providers.llm.gemini import GeminiLLM


class Chunk:
    def __init__(self, text: str) -> None:
        self.text = text


class FakeModels:
    def __init__(self, outcomes: list[Any]) -> None:
        self.outcomes = outcomes
        self.calls: list[dict[str, Any]] = []

    async def generate_content(self, *, model: str, contents: Any, config: Any) -> Any:
        self.calls.append({"config": config})
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return Chunk(outcome)

    async def generate_content_stream(self, *, model: str, contents: Any, config: Any) -> Any:
        self.calls.append({"config": config})
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome

        async def gen() -> Any:
            for item in outcome:
                if isinstance(item, Exception):
                    raise item
                yield Chunk(item)

        return gen()


def llm(*outcomes: Any) -> tuple[GeminiLLM, FakeModels]:
    models = FakeModels(list(outcomes))
    client = type("C", (), {"aio": type("A", (), {"models": models})()})()
    return GeminiLLM(api_key=None, model="gemini-x", client=client), models


def api_error(code: int, message: str = "nope") -> genai_errors.APIError:
    return genai_errors.APIError(code, {"error": {"message": message, "status": "X"}})


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch: pytest.MonkeyPatch) -> None:
    async def instant(_: float) -> None:
        return None

    monkeypatch.setattr("app.providers.llm.gemini.asyncio.sleep", instant)


DETECTION_JSON = (
    '{"is_question": true, "category": "project", "standalone_question": "Q?",'
    ' "is_follow_up": false}'
)


async def test_generate_json_uses_schema_and_validates() -> None:
    model, models = llm(DETECTION_JSON)
    result = await model.generate_json(system="s", prompt="p", schema=Detection)
    assert result.standalone_question == "Q?"
    config = models.calls[0]["config"]
    assert config.response_mime_type == "application/json"
    assert config.response_json_schema["title"] == "Detection"
    assert config.thinking_config.thinking_budget == 0


async def test_generate_json_retries_invalid_output_then_fails() -> None:
    model, _ = llm("not json", "{}", "[]")
    with pytest.raises(LLMError, match="unexpected response"):
        await model.generate_json(system="s", prompt="p", schema=Detection)


async def test_thinking_fallback() -> None:
    model, models = llm(api_error(400, "thinking is not supported"), DETECTION_JSON)
    await model.generate_json(system="s", prompt="p", schema=Detection)
    assert models.calls[1]["config"].thinking_config is None


async def test_stream_yields_text() -> None:
    model, _ = llm(["Hello ", "world"])
    assert [c async for c in model.stream_text(system="s", prompt="p")] == ["Hello ", "world"]


async def test_stream_retries_before_first_chunk_only() -> None:
    model, models = llm(api_error(503), ["ok"])
    assert [c async for c in model.stream_text(system="s", prompt="p")] == ["ok"]
    assert len(models.calls) == 2

    model, models = llm(["partial", api_error(503)], ["never used"])
    received: list[str] = []
    with pytest.raises(LLMError):
        async for c in model.stream_text(system="s", prompt="p"):
            received.append(c)
    assert received == ["partial"]  # no duplicated text from a silent retry
    assert len(models.calls) == 1


async def test_missing_key() -> None:
    with pytest.raises(LLMError, match="MEETMIND_GEMINI_API_KEY"):
        await GeminiLLM(api_key=None, model="m").generate_json(
            system="s", prompt="p", schema=Detection
        )
