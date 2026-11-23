"""ChromaDB-backed vector index (derived data; Postgres is the source of truth).

One collection per embedding model id, because vectors from different models or dimensions can't
be mixed. Every vector carries ``project_id`` metadata, and every query filters on it.
"""

import asyncio
import hashlib
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import chromadb
from chromadb.api import ClientAPI
from chromadb.config import Settings as ChromaSettings

from app.core.logging import get_logger

logger = get_logger(__name__)

COLLECTION_PREFIX = "knowledge_"


@dataclass(frozen=True)
class VectorItem:
    id: uuid.UUID
    embedding: list[float]
    project_id: uuid.UUID
    document_id: uuid.UUID | None


@dataclass(frozen=True)
class VectorHit:
    id: uuid.UUID
    score: float  # cosine similarity, higher is better


class VectorStore(Protocol):
    async def upsert(self, items: Sequence[VectorItem]) -> None: ...
    async def query(
        self, embedding: list[float], *, project_id: uuid.UUID, k: int
    ) -> list[VectorHit]: ...
    async def delete_ids(self, ids: Sequence[uuid.UUID]) -> None: ...
    async def delete_document(self, document_id: uuid.UUID) -> None: ...
    async def delete_project(self, project_id: uuid.UUID) -> None: ...


def create_chroma_client(path: Path) -> ClientAPI:
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    # Telemetry off: local-first means nothing leaves the machine unless a provider call needs to.
    return chromadb.PersistentClient(
        path=str(path), settings=ChromaSettings(anonymized_telemetry=False, allow_reset=False)
    )


def collection_name(model_id: str) -> str:
    return COLLECTION_PREFIX + hashlib.sha256(model_id.encode()).hexdigest()[:16]


class ChromaVectorStore:
    """Chroma's client is synchronous, so every call runs in a worker thread."""

    def __init__(self, client: ClientAPI, model_id: str) -> None:
        self._client = client
        self._name = collection_name(model_id)
        self._collection = client.get_or_create_collection(
            self._name,
            configuration={"hnsw": {"space": "cosine"}},
            metadata={"model_id": model_id},
            embedding_function=None,  # we always supply vectors; never download a local model
        )

    def prune_other_collections(self) -> list[str]:
        """Drop collections left behind by a previous embedding model."""
        dropped = []
        for collection in self._client.list_collections():
            name = collection.name
            if name.startswith(COLLECTION_PREFIX) and name != self._name:
                self._client.delete_collection(name)
                dropped.append(name)
        if dropped:
            logger.info("vector_collections_pruned", collections=dropped)
        return dropped

    async def upsert(self, items: Sequence[VectorItem]) -> None:
        if not items:
            return
        metadatas: list[Any] = [
            {"project_id": str(i.project_id), "document_id": str(i.document_id or "")}
            for i in items
        ]
        await asyncio.to_thread(
            self._collection.upsert,
            ids=[str(i.id) for i in items],
            embeddings=[i.embedding for i in items],  # type: ignore[arg-type]
            metadatas=metadatas,
        )

    async def query(
        self, embedding: list[float], *, project_id: uuid.UUID, k: int
    ) -> list[VectorHit]:
        result = await asyncio.to_thread(
            self._collection.query,
            query_embeddings=[embedding],  # type: ignore[arg-type]
            n_results=k,
            where={"project_id": str(project_id)},
            include=["distances"],
        )
        ids = result["ids"][0] if result["ids"] else []
        distances = (result.get("distances") or [[]])[0]
        return [
            VectorHit(id=uuid.UUID(i), score=1.0 - float(d))
            for i, d in zip(ids, distances, strict=True)
        ]

    async def delete_ids(self, ids: Sequence[uuid.UUID]) -> None:
        if ids:
            await asyncio.to_thread(self._collection.delete, ids=[str(i) for i in ids])

    async def delete_document(self, document_id: uuid.UUID) -> None:
        await asyncio.to_thread(self._collection.delete, where={"document_id": str(document_id)})

    async def delete_project(self, project_id: uuid.UUID) -> None:
        await asyncio.to_thread(self._collection.delete, where={"project_id": str(project_id)})
