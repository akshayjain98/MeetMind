import asyncio
from collections.abc import Sequence

import pytest

from app.providers.embeddings import EmbeddingError
from app.providers.embeddings.cache import CachedQueryEmbedder


class CountingEmbedder:
    def __init__(self, *, fail: int = 0) -> None:
        self.calls: list[str] = []
        self.fail = fail

    @property
    def model_id(self) -> str:
        return "count@2"

    @property
    def dimensions(self) -> int:
        return 2

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return [[1.0, 0.0] for _ in texts]

    async def embed_query(self, text: str) -> list[float]:
        self.calls.append(text)
        await asyncio.sleep(0.01)
        if self.fail:
            self.fail -= 1
            raise EmbeddingError("boom")
        return [float(len(text)), 1.0]


async def test_concurrent_lookups_share_one_request() -> None:
    inner = CountingEmbedder()
    cached = CachedQueryEmbedder(inner)
    a, b = await asyncio.gather(cached.embed_query("why kafka"), cached.embed_query("why kafka"))
    assert a == b == [9.0, 1.0]
    assert await cached.embed_query("why kafka") == a
    assert inner.calls == ["why kafka"]
    assert cached.model_id == "count@2"


async def test_failures_are_retried_not_cached() -> None:
    inner = CountingEmbedder(fail=1)
    cached = CachedQueryEmbedder(inner)
    with pytest.raises(EmbeddingError):
        await cached.embed_query("q")
    assert await cached.embed_query("q") == [1.0, 1.0]
    assert inner.calls == ["q", "q"]


async def test_one_caller_cancelling_does_not_cancel_the_others() -> None:
    cached = CachedQueryEmbedder(CountingEmbedder())
    first = asyncio.create_task(cached.embed_query("q"))
    second = asyncio.create_task(cached.embed_query("q"))
    await asyncio.sleep(0)
    first.cancel()
    assert await second == [1.0, 1.0]


async def test_oldest_entries_are_evicted() -> None:
    inner = CountingEmbedder()
    cached = CachedQueryEmbedder(inner, max_entries=2)
    for text in ("a", "b", "c", "a"):
        await cached.embed_query(text)
    assert inner.calls == ["a", "b", "c", "a"]
