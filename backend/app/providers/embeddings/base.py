from collections.abc import Sequence
from typing import Protocol


class EmbeddingError(Exception):
    """Embedding failed. The message is safe to show to users (no secrets, no raw payloads)."""


class EmbeddingProvider(Protocol):
    @property
    def model_id(self) -> str:
        """Stable id of model + dimensions, e.g. ``gemini:gemini-embedding-001@768``.

        Stored on every knowledge row and used to name the vector collection: changing it means
        everything gets re-embedded.
        """
        ...

    @property
    def dimensions(self) -> int: ...

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]: ...

    async def embed_query(self, text: str) -> list[float]: ...
