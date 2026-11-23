import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import KnowledgeSourceType, ProjectDocument, ProjectKnowledge
from app.providers.embeddings import EmbeddingProvider
from app.rag.vector_store import VectorStore


@dataclass(frozen=True)
class RetrievedChunk:
    id: uuid.UUID
    content: str
    source_type: KnowledgeSourceType
    source_ref: str | None
    document_id: uuid.UUID | None
    document_name: str | None
    score: float


class Retriever:
    """Semantic search within one project.

    Vector hits are re-read from Postgres, the source of truth, with a ``project_id`` filter.
    Stale vectors (rows deleted after indexing, or another project's ids) are dropped, so the
    derived index can never leak or resurrect data.
    """

    OVERFETCH = 2

    def __init__(
        self, session: AsyncSession, embedder: EmbeddingProvider, vectors: VectorStore
    ) -> None:
        self._session = session
        self._embedder = embedder
        self._vectors = vectors

    async def search(
        self, project_id: uuid.UUID, query: str, *, k: int, min_score: float = 0.0
    ) -> list[RetrievedChunk]:
        embedding = await self._embedder.embed_query(query)
        hits = await self._vectors.query(embedding, project_id=project_id, k=k * self.OVERFETCH)
        hits = [h for h in hits if h.score >= min_score]
        if not hits:
            return []

        rows = await self._session.execute(
            select(ProjectKnowledge, ProjectDocument.original_filename)
            .outerjoin(ProjectDocument, ProjectDocument.id == ProjectKnowledge.document_id)
            .where(
                ProjectKnowledge.id.in_([h.id for h in hits]),
                ProjectKnowledge.project_id == project_id,
                ProjectKnowledge.embedding_model == self._embedder.model_id,
            )
        )
        by_id = {row.id: (row, name) for row, name in rows.all()}
        results: list[RetrievedChunk] = []
        for hit in hits:  # keep vector ranking order
            found = by_id.get(hit.id)
            if found is None:
                continue
            row, name = found
            results.append(
                RetrievedChunk(
                    id=row.id,
                    content=row.content,
                    source_type=row.source_type,
                    source_ref=row.source_ref,
                    document_id=row.document_id,
                    document_name=name,
                    score=round(hit.score, 4),
                )
            )
            if len(results) == k:
                break
        return results
