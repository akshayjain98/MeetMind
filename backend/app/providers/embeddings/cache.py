"""Share query embeddings between concurrent lookups of the same text."""

import asyncio
from collections import OrderedDict
from collections.abc import Sequence

from app.providers.embeddings.base import EmbeddingProvider


class CachedQueryEmbedder:
    """Wraps an embedder so the same query text is embedded once.

    During a meeting, evidence retrieval and the prepared-answer lookup both embed the
    interviewer's turn at the same moment: they share one request (an in-flight task), not two.
    Failed requests aren't cached.
    """

    def __init__(self, inner: EmbeddingProvider, *, max_entries: int = 256) -> None:
        self._inner = inner
        self._max = max_entries
        self._entries: OrderedDict[str, asyncio.Task[list[float]]] = OrderedDict()

    @property
    def model_id(self) -> str:
        return self._inner.model_id

    @property
    def dimensions(self) -> int:
        return self._inner.dimensions

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return await self._inner.embed_documents(texts)

    async def embed_query(self, text: str) -> list[float]:
        task = self._entries.get(text)
        if task is None or (task.done() and (task.cancelled() or task.exception())):
            task = asyncio.ensure_future(self._inner.embed_query(text))
            self._entries[text] = task
            while len(self._entries) > self._max:
                self._entries.popitem(last=False)
        else:
            self._entries.move_to_end(text)
        # One caller giving up (cancelled) mustn't cancel the request the others wait on.
        return await asyncio.shield(task)
