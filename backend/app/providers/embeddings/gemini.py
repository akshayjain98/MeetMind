import asyncio
import math
from collections.abc import Sequence

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from app.core.logging import get_logger
from app.providers.embeddings.base import EmbeddingError

logger = get_logger(__name__)

_RETRYABLE = {408, 429, 500, 502, 503, 504}


class GeminiEmbeddingProvider:
    """Gemini text embeddings with retrieval task types, batching and retry.

    Uses a text-only model (default ``gemini-embedding-001``). The SDK sends other Gemini embedding
    models down a multimodal path that changes how a batch of strings is interpreted.
    """

    BATCH_SIZE = 64
    MAX_ATTEMPTS = 4

    def __init__(
        self,
        *,
        api_key: str | None,
        model: str,
        dimensions: int,
        client: genai.Client | None = None,
    ) -> None:
        self._model = model
        self._dims = dimensions
        self._client = client or (genai.Client(api_key=api_key) if api_key else None)

    @property
    def model_id(self) -> str:
        return f"gemini:{self._model}@{self._dims}"

    @property
    def dimensions(self) -> int:
        return self._dims

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for start in range(0, len(texts), self.BATCH_SIZE):
            batch = list(texts[start : start + self.BATCH_SIZE])
            out.extend(await self._embed(batch, "RETRIEVAL_DOCUMENT"))
        return out

    async def embed_query(self, text: str) -> list[float]:
        return (await self._embed([text], "RETRIEVAL_QUERY"))[0]

    async def _embed(self, texts: list[str], task_type: str) -> list[list[float]]:
        if self._client is None:
            raise EmbeddingError(
                "Gemini API key not configured. Set MEETMIND_GEMINI_API_KEY in backend/.env."
            )
        config = types.EmbedContentConfig(task_type=task_type, output_dimensionality=self._dims)
        for attempt in range(1, self.MAX_ATTEMPTS + 1):
            try:
                response = await self._client.aio.models.embed_content(
                    model=self._model,
                    contents=texts,
                    config=config,
                )
                break
            except genai_errors.APIError as exc:
                retryable = exc.code in _RETRYABLE
                logger.warning(
                    "embedding_request_failed", code=exc.code, attempt=attempt, retryable=retryable
                )
                if not retryable or attempt == self.MAX_ATTEMPTS:
                    raise EmbeddingError(f"Embedding request failed (HTTP {exc.code}).") from exc
                await asyncio.sleep(2 ** (attempt - 1))
            except Exception as exc:  # network errors, timeouts
                if attempt == self.MAX_ATTEMPTS:
                    raise EmbeddingError("Embedding service unreachable.") from exc
                await asyncio.sleep(2 ** (attempt - 1))

        embeddings = response.embeddings or []
        if len(embeddings) != len(texts):
            raise EmbeddingError("Embedding service returned an unexpected number of vectors.")
        # Truncated (output_dimensionality) Gemini vectors aren't unit length; normalize so cosine
        # similarity behaves.
        return [_normalize(list(e.values or [])) for e in embeddings]


def _normalize(vector: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vector))
    if norm == 0:
        raise EmbeddingError("Embedding service returned an empty vector.")
    return [v / norm for v in vector]
