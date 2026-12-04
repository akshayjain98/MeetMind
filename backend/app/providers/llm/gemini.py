import asyncio
from collections.abc import AsyncIterator
from typing import TypeVar

from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from pydantic import BaseModel, ValidationError

from app.core.logging import get_logger
from app.providers.llm.base import LLMError

logger = get_logger(__name__)

T = TypeVar("T", bound=BaseModel)
_RETRYABLE = {408, 429, 500, 502, 503, 504}


class GeminiLLM:
    """Gemini text generation: structured JSON (detection) and streaming text (answers)."""

    JSON_TIMEOUT_S = 10.0
    FIRST_TOKEN_TIMEOUT_S = 20.0
    MAX_ATTEMPTS = 3
    WARM_UP_TIMEOUT_S = 5.0

    def __init__(
        self, *, api_key: str | None, model: str, client: genai.Client | None = None
    ) -> None:
        self._model = model
        self._client = client or (genai.Client(api_key=api_key) if api_key else None)
        self._disable_thinking = True  # latency matters; dropped if the model rejects it

    @property
    def model_id(self) -> str:
        return f"gemini:{self._model}"

    async def warm_up(self) -> None:
        """Do the TLS handshake before the first question, not on the answer's critical path.

        A cheap metadata request on the (shared) client leaves a pooled connection open.
        """
        if self._client is None:
            return
        try:
            async with asyncio.timeout(self.WARM_UP_TIMEOUT_S):
                await self._client.aio.models.get(model=self._model)
        except Exception as exc:  # best effort: the real request will retry and report
            logger.info("llm_warm_up_failed", error=type(exc).__name__)

    def _require_client(self) -> genai.Client:
        if self._client is None:
            raise LLMError(
                "Gemini API key not configured. Set MEETMIND_GEMINI_API_KEY in backend/.env."
            )
        return self._client

    def _config(self, system: str, **extra: object) -> types.GenerateContentConfig:
        return types.GenerateContentConfig(
            system_instruction=system,
            thinking_config=(
                types.ThinkingConfig(thinking_budget=0) if self._disable_thinking else None
            ),
            **extra,  # type: ignore[arg-type]
        )

    def _thinking_rejected(self, exc: genai_errors.APIError) -> bool:
        if exc.code == 400 and self._disable_thinking and "thinking" in str(exc).lower():
            logger.info("llm_thinking_config_unsupported", model=self._model)
            self._disable_thinking = False
            return True
        return False

    async def generate_json(self, *, system: str, prompt: str, schema: type[T]) -> T:
        client = self._require_client()
        for attempt in range(1, self.MAX_ATTEMPTS + 1):
            try:
                async with asyncio.timeout(self.JSON_TIMEOUT_S):
                    response = await client.aio.models.generate_content(
                        model=self._model,
                        contents=prompt,
                        config=self._config(
                            system,
                            temperature=0.0,
                            response_mime_type="application/json",
                            response_json_schema=schema.model_json_schema(),
                        ),
                    )
                return schema.model_validate_json(response.text or "")
            except genai_errors.APIError as exc:
                if self._thinking_rejected(exc):
                    continue
                if exc.code not in _RETRYABLE or attempt == self.MAX_ATTEMPTS:
                    raise LLMError(f"Model request failed (HTTP {exc.code}).") from exc
            except ValidationError as exc:
                if attempt == self.MAX_ATTEMPTS:
                    raise LLMError("Model returned an unexpected response.") from exc
            except TimeoutError as exc:
                if attempt == self.MAX_ATTEMPTS:
                    raise LLMError("Model request timed out.") from exc
            except Exception as exc:
                if attempt == self.MAX_ATTEMPTS:
                    raise LLMError("Model service unreachable.") from exc
            await asyncio.sleep(0.3 * 2 ** (attempt - 1))
        raise LLMError("Model request failed.")  # pragma: no cover

    async def stream_text(self, *, system: str, prompt: str) -> AsyncIterator[str]:
        """Retries only before the first chunk; once text has been shown, a failure is final."""
        client = self._require_client()
        for attempt in range(1, self.MAX_ATTEMPTS + 1):
            started = False
            try:
                async with asyncio.timeout(self.FIRST_TOKEN_TIMEOUT_S) as deadline:
                    stream = await client.aio.models.generate_content_stream(
                        model=self._model,
                        contents=prompt,
                        config=self._config(system, temperature=0.3, max_output_tokens=1_024),
                    )
                    async for chunk in stream:
                        if not started:
                            started = True
                            deadline.reschedule(None)  # first token arrived; no overall cap here
                        if chunk.text:
                            yield chunk.text
                return
            except genai_errors.APIError as exc:
                if not started and self._thinking_rejected(exc):
                    continue
                if started or exc.code not in _RETRYABLE or attempt == self.MAX_ATTEMPTS:
                    raise LLMError(f"Model request failed (HTTP {exc.code}).") from exc
            except TimeoutError as exc:
                if started or attempt == self.MAX_ATTEMPTS:
                    raise LLMError("Model request timed out.") from exc
            except (asyncio.CancelledError, GeneratorExit):
                raise
            except Exception as exc:
                if started or attempt == self.MAX_ATTEMPTS:
                    raise LLMError("Model service unreachable.") from exc
            await asyncio.sleep(0.3 * 2 ** (attempt - 1))
