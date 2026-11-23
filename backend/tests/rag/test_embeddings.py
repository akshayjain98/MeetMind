import math
from typing import Any

import pytest
from google.genai import errors as genai_errors

from app.core.config import Settings
from app.providers.embeddings import EmbeddingError, build_embedding_provider
from app.providers.embeddings.gemini import GeminiEmbeddingProvider
from app.providers.embeddings.hashing import HashingEmbeddingProvider


def cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))


async def test_hash_embedder_is_normalized_deterministic_and_lexical() -> None:
    e = HashingEmbeddingProvider(dimensions=128)
    a, b, c = await e.embed_documents(
        ["Kafka event streaming", "kafka streaming events", "Quarterly sales report"]
    )
    assert math.isclose(math.sqrt(sum(v * v for v in a)), 1.0, rel_tol=1e-9)
    assert a == (await e.embed_documents(["Kafka event streaming"]))[0]
    assert cosine(a, b) > cosine(a, c)
    assert e.model_id == "hash:v1@128"


# ---------------------------------------------------------------- Gemini (fake client)


class _Embedding:
    def __init__(self, values: list[float]) -> None:
        self.values = values


class _Response:
    def __init__(self, n: int, dims: int) -> None:
        self.embeddings = [_Embedding([3.0] + [0.0] * (dims - 2) + [4.0]) for _ in range(n)]


class FakeModels:
    def __init__(self, dims: int, failures: list[int] | None = None) -> None:
        self.calls: list[dict[str, Any]] = []
        self.dims = dims
        self.failures = list(failures or [])

    async def embed_content(self, *, model: str, contents: list[str], config: Any) -> _Response:
        self.calls.append({"model": model, "n": len(contents), "task": config.task_type})
        if self.failures:
            code = self.failures.pop(0)
            raise genai_errors.APIError(code, {"error": {"message": "nope", "status": "X"}})
        return _Response(len(contents), self.dims)


class FakeClient:
    def __init__(self, models: FakeModels) -> None:
        self.aio = type("Aio", (), {"models": models})()


def gemini(models: FakeModels) -> GeminiEmbeddingProvider:
    return GeminiEmbeddingProvider(
        api_key=None,
        model="gemini-embedding-001",
        dimensions=models.dims,
        client=FakeClient(models),  # type: ignore[arg-type]
    )


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch: pytest.MonkeyPatch) -> None:
    async def instant(_: float) -> None:
        return None

    monkeypatch.setattr("app.providers.embeddings.gemini.asyncio.sleep", instant)


async def test_gemini_batches_and_uses_task_types() -> None:
    models = FakeModels(dims=8)
    provider = gemini(models)
    vectors = await provider.embed_documents([f"t{i}" for i in range(130)])
    assert len(vectors) == 130
    assert [c["n"] for c in models.calls] == [64, 64, 2]
    assert {c["task"] for c in models.calls} == {"RETRIEVAL_DOCUMENT"}
    await provider.embed_query("q")
    assert models.calls[-1]["task"] == "RETRIEVAL_QUERY"
    assert provider.model_id == "gemini:gemini-embedding-001@8"


async def test_gemini_vectors_are_normalized() -> None:
    vector = await gemini(FakeModels(dims=8)).embed_query("q")
    assert math.isclose(math.sqrt(sum(v * v for v in vector)), 1.0)
    assert vector[0] == pytest.approx(0.6)


async def test_gemini_retries_transient_errors() -> None:
    models = FakeModels(dims=8, failures=[429, 503])
    assert len(await gemini(models).embed_documents(["a"])) == 1
    assert len(models.calls) == 3


async def test_gemini_gives_up_after_max_attempts() -> None:
    models = FakeModels(dims=8, failures=[503] * 10)
    with pytest.raises(EmbeddingError, match="HTTP 503"):
        await gemini(models).embed_documents(["a"])
    assert len(models.calls) == GeminiEmbeddingProvider.MAX_ATTEMPTS


async def test_gemini_does_not_retry_client_errors() -> None:
    models = FakeModels(dims=8, failures=[400])
    with pytest.raises(EmbeddingError, match="HTTP 400"):
        await gemini(models).embed_documents(["a"])
    assert len(models.calls) == 1


async def test_gemini_without_key_fails_clearly() -> None:
    provider = GeminiEmbeddingProvider(api_key=None, model="m", dimensions=8)
    with pytest.raises(EmbeddingError, match="MEETMIND_GEMINI_API_KEY"):
        await provider.embed_query("q")


def test_factory_selects_provider() -> None:
    assert isinstance(
        build_embedding_provider(Settings(embedding_provider="hash", embedding_dimensions=64)),
        HashingEmbeddingProvider,
    )
    assert isinstance(build_embedding_provider(Settings()), GeminiEmbeddingProvider)
