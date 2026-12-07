"""Find the prepared answer for a live question."""

import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.logging import get_logger
from app.models import PreparedAnswer, PreparedStatus
from app.providers.embeddings import EmbeddingProvider

logger = get_logger(__name__)


@dataclass(frozen=True)
class PreparedHit:
    id: uuid.UUID
    question: str
    answer_text: str
    missing_information: list[str]
    evidence: list[dict[str, Any]]
    score: float
    answer_style: str | None = None
    edited: bool = False


class PreparedMatcher:
    """Nearest prepared question by cosine similarity of question embeddings, if close enough.

    Exact search over one project's ready rows (tens, at most a hundred): no index needed.
    """

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        embedder: EmbeddingProvider,
        *,
        min_score: float,
    ) -> None:
        self._session_factory = session_factory
        self._embedder = embedder
        self._min_score = min_score

    async def match(self, project_id: uuid.UUID, question: str) -> PreparedHit | None:
        """Never raises: without a match, the answer is just generated as usual."""
        try:
            return await self._match(project_id, question)
        except Exception:
            logger.warning("prepared_lookup_failed", exc_info=True)
            return None

    async def _match(self, project_id: uuid.UUID, question: str) -> PreparedHit | None:
        async with self._session_factory() as db:
            # Most projects have no prep: skip the embedding request entirely for them.
            has_any = await db.scalar(
                select(PreparedAnswer.id).where(*self._usable(project_id)).limit(1)
            )
            if has_any is None:
                return None
            embedding = await self._embedder.embed_query(question)
            distance = PreparedAnswer.embedding.cosine_distance(embedding).label("distance")
            row = (
                await db.execute(
                    select(PreparedAnswer, distance)
                    .where(*self._usable(project_id))
                    .order_by(distance)
                    .limit(1)
                )
            ).first()
        if row is None:
            return None
        prepared, dist = row
        score = round(1.0 - float(dist), 4)
        matched = score >= self._min_score  # also false for NaN (zero vectors)
        logger.info("prepared_lookup", score=score, matched=matched, prepared_id=str(prepared.id))
        if not matched:
            return None
        return PreparedHit(
            id=prepared.id,
            question=prepared.question,
            answer_text=prepared.answer_text,
            missing_information=list(prepared.missing_information),
            evidence=list(prepared.evidence),
            score=score,
            answer_style=prepared.answer_style,
            edited=prepared.edited,
        )

    def _usable(self, project_id: uuid.UUID) -> list[Any]:
        return [
            PreparedAnswer.project_id == project_id,
            PreparedAnswer.status == PreparedStatus.READY,
            PreparedAnswer.embedding_model == self._embedder.model_id,
            PreparedAnswer.embedding.is_not(None),
            PreparedAnswer.answer_text != "",
        ]
