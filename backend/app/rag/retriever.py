import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import KnowledgeSourceType, ProjectDocument, ProjectKnowledge
from app.providers.embeddings import EmbeddingProvider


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
    """Semantic search within one project, in a single pgvector query.

    Exact (sequential) cosine search over the project's rows: filtering by ``project_id`` first
    keeps the scan small at this scale and gives exact results, where an approximate index with a
    post-filter could miss hits. Only vectors from the current embedding model are compared.
    """

    def __init__(self, session: AsyncSession, embedder: EmbeddingProvider) -> None:
        self._session = session
        self._embedder = embedder

    async def search(
        self, project_id: uuid.UUID, query: str, *, k: int, min_score: float = 0.0
    ) -> list[RetrievedChunk]:
        embedding = await self._embedder.embed_query(query)
        distance = ProjectKnowledge.embedding.cosine_distance(embedding).label("distance")
        rows = await self._session.execute(
            select(ProjectKnowledge, ProjectDocument.original_filename, distance)
            .outerjoin(ProjectDocument, ProjectDocument.id == ProjectKnowledge.document_id)
            .where(
                ProjectKnowledge.project_id == project_id,
                ProjectKnowledge.embedding_model == self._embedder.model_id,
                ProjectKnowledge.embedding.is_not(None),
            )
            .order_by(distance)
            .limit(k)
        )
        results: list[RetrievedChunk] = []
        for row, name, dist in rows.all():
            score = 1.0 - float(dist)  # cosine similarity, higher is better
            if not score >= min_score:  # also drops NaN (zero vectors)
                continue
            results.append(
                RetrievedChunk(
                    id=row.id,
                    content=row.content,
                    source_type=row.source_type,
                    source_ref=row.source_ref,
                    document_id=row.document_id,
                    document_name=name,
                    score=round(score, 4),
                )
            )
        return results
