"""Startup recovery: work interrupted by a crash is picked up again by the worker."""

import hashlib
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.models import DocumentStatus, Project, ProjectDocument, ProjectKnowledge, UserProfile
from app.providers.embeddings.hashing import HashingEmbeddingProvider
from app.rag.extraction import CONTENT_TYPES, DocumentKind
from app.rag.indexer import ChunkingConfig, KnowledgeIndexer
from app.rag.vector_store import ChromaVectorStore, create_chroma_client
from app.rag.worker import IngestionWorker
from app.storage.files import LocalFileStorage

pytestmark = pytest.mark.integration


async def body(data: bytes) -> AsyncIterator[bytes]:
    yield data


async def test_recovery_finishes_interrupted_work(
    engine: AsyncEngine, clean_db: None, tmp_path: Path
) -> None:
    storage = LocalFileStorage(tmp_path)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    content = b"Kafka consumers are idempotent.\n\nThe ledger uses double-entry bookkeeping."

    # State left behind by a "crash": a document stuck in processing, and a project whose field
    # chunks were never written.
    async with factory() as session:
        project = Project(
            profile=UserProfile(username="alice", password_hash="x", full_name="A"),
            name="Payments",
            overview="Card payments.",
        )
        session.add(project)
        await session.flush()
        staged = await storage.stage(body(content), max_bytes=1_000_000)
        doc = ProjectDocument(
            project_id=project.id,
            original_filename="notes.txt",
            stored_path=storage.commit(staged, project.id, ".txt"),
            content_type=CONTENT_TYPES[DocumentKind.TEXT],
            size_bytes=len(content),
            sha256=hashlib.sha256(content).hexdigest(),
            status=DocumentStatus.PROCESSING,
        )
        session.add(doc)
        await session.commit()

    embedder = HashingEmbeddingProvider(64)
    vectors = ChromaVectorStore(create_chroma_client(tmp_path / "chroma"), embedder.model_id)
    worker = IngestionWorker(
        factory,
        lambda s: KnowledgeIndexer(s, embedder, vectors, storage, ChunkingConfig(300, 50)),
    )
    worker.start()
    try:
        worker.enqueue_recovery()
        await worker.drain()
    finally:
        await worker.stop()

    async with AsyncSession(engine) as session:
        recovered = await session.get(ProjectDocument, doc.id)
        assert recovered is not None and recovered.status is DocumentStatus.READY
        total = await session.scalar(select(func.count()).select_from(ProjectKnowledge))
        unembedded = await session.scalar(
            select(func.count())
            .select_from(ProjectKnowledge)
            .where(ProjectKnowledge.embedding_model.is_(None))
        )
    assert total and total >= 3  # document chunk(s) + facts + overview
    assert unembedded == 0


async def test_worker_survives_a_failing_job(
    engine: AsyncEngine, clean_db: None, tmp_path: Path
) -> None:
    calls: list[str] = []

    class Boom:
        def __init__(self, _: AsyncSession) -> None: ...

        async def sync_project_fields(self, project_id: object) -> None:
            calls.append("boom")
            raise RuntimeError("unexpected")

        async def embed_pending(self) -> int:
            calls.append("pending")
            return 0

    import uuid

    worker = IngestionWorker(async_sessionmaker(engine), Boom)  # type: ignore[arg-type]
    worker.start()
    try:
        worker.enqueue_project_fields(uuid.uuid4())
        worker.enqueue_pending()
        await worker.drain()
    finally:
        await worker.stop()
    assert calls == ["boom", "pending"]
