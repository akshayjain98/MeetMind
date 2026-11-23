"""Turns documents and project fields into embedded, searchable knowledge chunks."""

import asyncio
import hashlib
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.models import (
    DocumentStatus,
    KnowledgeSourceType,
    Project,
    ProjectDocument,
    ProjectKnowledge,
)
from app.providers.embeddings import EmbeddingError, EmbeddingProvider
from app.rag.chunking import chunk_sections
from app.rag.extraction import (
    CONTENT_TYPES,
    DocumentKind,
    ExtractionError,
    extract_sections,
)
from app.rag.project_fields import FIELD_LABELS, render_project_sections
from app.rag.vector_store import VectorItem, VectorStore
from app.storage.files import LocalFileStorage

logger = get_logger(__name__)

_KIND_BY_CONTENT_TYPE = {v: k for k, v in CONTENT_TYPES.items()}


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


@dataclass(frozen=True)
class ChunkingConfig:
    size: int
    overlap: int


class KnowledgeIndexer:
    def __init__(
        self,
        session: AsyncSession,
        embedder: EmbeddingProvider,
        vectors: VectorStore,
        storage: LocalFileStorage,
        chunking: ChunkingConfig,
    ) -> None:
        self._session = session
        self._embedder = embedder
        self._vectors = vectors
        self._storage = storage
        self._chunking = chunking

    # ------------------------------------------------------------------ documents

    async def process_document(self, document_id: uuid.UUID) -> None:
        doc = await self._session.get(ProjectDocument, document_id)
        if doc is None:
            return  # deleted while queued
        doc.status, doc.error_message = DocumentStatus.PROCESSING, None
        await self._session.commit()
        log = logger.bind(document_id=str(document_id), project_id=str(doc.project_id))

        try:
            kind = _KIND_BY_CONTENT_TYPE.get(doc.content_type)
            if kind is None:
                raise ExtractionError("Unsupported stored content type.")
            path = self._storage.resolve(doc.stored_path)
            sections = await asyncio.to_thread(extract_sections, path, DocumentKind(kind))
            chunks = chunk_sections(
                sections, size=self._chunking.size, overlap=self._chunking.overlap
            )

            # Reprocessing replaces any previous chunks for this document.
            await self._vectors.delete_document(doc.id)
            await self._session.execute(
                delete(ProjectKnowledge).where(ProjectKnowledge.document_id == doc.id)
            )
            rows = [
                ProjectKnowledge(
                    project_id=doc.project_id,
                    document_id=doc.id,
                    source_type=KnowledgeSourceType.DOCUMENT,
                    source_ref=c.source_ref,
                    chunk_index=c.index,
                    content=c.text,
                    content_sha256=sha256(c.text),
                    token_count=_approx_tokens(c.text),
                )
                for c in chunks
            ]
            self._session.add_all(rows)
            await self._session.flush()
            await self._embed_and_store(rows, header=f"Document: {doc.original_filename}")

            doc.status, doc.chunk_count = DocumentStatus.READY, len(rows)
            await self._session.commit()
            log.info("document_indexed", chunks=len(rows))
        except (ExtractionError, EmbeddingError) as exc:
            log.warning("document_failed", reason=str(exc))
            await self._fail_document(document_id, str(exc))
        except Exception:
            log.exception("document_failed_unexpectedly")
            await self._fail_document(document_id, "Processing failed unexpectedly.")

    async def _fail_document(self, document_id: uuid.UUID, message: str) -> None:
        await self._session.rollback()
        await self._vectors.delete_document(document_id)
        await self._session.execute(
            delete(ProjectKnowledge).where(ProjectKnowledge.document_id == document_id)
        )
        doc = await self._session.get(ProjectDocument, document_id)
        if doc is not None:
            doc.status, doc.error_message, doc.chunk_count = DocumentStatus.FAILED, message, 0
        await self._session.commit()

    # ------------------------------------------------------------------ project fields

    async def sync_project_fields(self, project_id: uuid.UUID) -> None:
        """Bring field chunks in line with the project's current fields.

        Incremental: chunks whose (field, index, content, model) are unchanged keep their
        embeddings; only new or changed chunks are embedded.
        """
        project = await self._session.get(Project, project_id)
        if project is None:
            return

        desired: dict[tuple[str, int], str] = {}
        for section in render_project_sections(project):
            for chunk in chunk_sections(
                [section], size=self._chunking.size, overlap=self._chunking.overlap
            ):
                desired[(section.label or "", chunk.index)] = chunk.text

        existing = (
            await self._session.scalars(
                select(ProjectKnowledge).where(
                    ProjectKnowledge.project_id == project_id,
                    ProjectKnowledge.source_type == KnowledgeSourceType.PROJECT_FIELD,
                )
            )
        ).all()
        keep: set[tuple[str, int]] = set()
        stale: list[uuid.UUID] = []
        for row in existing:
            key = (row.source_ref or "", row.chunk_index)
            text = desired.get(key)
            if (
                text is not None
                and row.content_sha256 == sha256(text)
                and row.embedding_model == self._embedder.model_id
            ):
                keep.add(key)
            else:
                stale.append(row.id)

        if stale:
            await self._vectors.delete_ids(stale)
            await self._session.execute(
                delete(ProjectKnowledge).where(ProjectKnowledge.id.in_(stale))
            )
        new_rows = [
            ProjectKnowledge(
                project_id=project_id,
                source_type=KnowledgeSourceType.PROJECT_FIELD,
                source_ref=field,
                chunk_index=index,
                content=text,
                content_sha256=sha256(text),
                token_count=_approx_tokens(text),
            )
            for (field, index), text in desired.items()
            if (field, index) not in keep
        ]
        self._session.add_all(new_rows)
        await self._session.flush()
        try:
            await self._embed_and_store(new_rows, header=f"Project: {project.name}")
        except EmbeddingError as exc:
            # Rows stay with embedding_model NULL; embed_pending() retries them later.
            logger.warning("project_fields_embedding_failed", reason=str(exc))
        await self._session.commit()
        logger.info(
            "project_fields_synced",
            project_id=str(project_id),
            unchanged=len(keep),
            removed=len(stale),
            added=len(new_rows),
        )

    # ------------------------------------------------------------------ recovery

    async def embed_pending(self, batch_size: int = 256) -> int:
        """Embed rows that have no vector for the current model (crash recovery, model change)."""
        total = 0
        while True:
            result = await self._session.execute(
                select(ProjectKnowledge, ProjectDocument.original_filename, Project.name)
                .join(Project, Project.id == ProjectKnowledge.project_id)
                .outerjoin(ProjectDocument, ProjectDocument.id == ProjectKnowledge.document_id)
                .where(
                    or_(
                        ProjectKnowledge.embedding_model.is_(None),
                        ProjectKnowledge.embedding_model != self._embedder.model_id,
                    )
                )
                .order_by(ProjectKnowledge.created_at)
                .limit(batch_size)
            )
            batch = result.all()
            if not batch:
                return total
            rows = [r[0] for r in batch]
            headers = [f"Document: {r[1]}" if r[1] else f"Project: {r[2]}" for r in batch]
            await self._embed_and_store(rows, headers=headers)
            await self._session.commit()
            total += len(rows)
            logger.info("pending_embeddings_processed", count=len(rows))

    # ------------------------------------------------------------------ shared

    async def _embed_and_store(
        self,
        rows: Sequence[ProjectKnowledge],
        *,
        header: str | None = None,
        headers: Sequence[str] | None = None,
    ) -> None:
        if not rows:
            return
        heads = list(headers) if headers is not None else [header or ""] * len(rows)
        texts = [embedding_text(h, r) for h, r in zip(heads, rows, strict=True)]
        vectors = await self._embedder.embed_documents(texts)
        await self._vectors.upsert(
            [
                VectorItem(
                    id=row.id,
                    embedding=vector,
                    project_id=row.project_id,
                    document_id=row.document_id,
                )
                for row, vector in zip(rows, vectors, strict=True)
            ]
        )
        now = datetime.now(UTC)
        for row in rows:
            row.embedding_model, row.embedded_at = self._embedder.model_id, now


def embedding_text(header: str, row: ProjectKnowledge) -> str:
    """Embed the chunk with light context (where it came from), but store the plain chunk."""
    ref = row.source_ref
    if row.source_type == KnowledgeSourceType.PROJECT_FIELD and ref:
        ref = FIELD_LABELS.get(ref, ref)
    context = f"{header} — {ref}" if ref else header
    return f"{context}\n\n{row.content}"


def _approx_tokens(text: str) -> int:
    return max(1, len(text) // 4)
