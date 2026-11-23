"""Indexer + retriever against real Postgres with pgvector."""

import hashlib
import uuid
from collections.abc import Sequence
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    DocumentStatus,
    KnowledgeSourceType,
    Project,
    ProjectDocument,
    ProjectKnowledge,
)
from app.providers.embeddings.hashing import HashingEmbeddingProvider
from app.rag.extraction import CONTENT_TYPES, DocumentKind
from app.rag.indexer import ChunkingConfig, KnowledgeIndexer
from app.rag.retriever import Retriever
from app.storage.files import LocalFileStorage
from tests.integration.test_models import make_profile

pytestmark = pytest.mark.integration


class CountingEmbedder(HashingEmbeddingProvider):
    def __init__(self, dimensions: int = 128, version: str = "v1") -> None:
        super().__init__(dimensions)
        self.embedded: list[str] = []
        self._version = version

    @property
    def model_id(self) -> str:
        return f"hash:{self._version}@{self.dimensions}"

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        self.embedded.extend(texts)
        return await super().embed_documents(texts)


class Rig:
    def __init__(self, session: AsyncSession, tmp_path: Path, embedder: CountingEmbedder) -> None:
        self.session = session
        self.storage = LocalFileStorage(tmp_path)
        self.embedder = embedder
        self.indexer = KnowledgeIndexer(
            session, embedder, self.storage, ChunkingConfig(size=300, overlap=50)
        )
        self.retriever = Retriever(session, embedder)

    def with_embedder(self, embedder: CountingEmbedder) -> "Rig":
        rig = Rig.__new__(Rig)
        rig.session, rig.storage, rig.embedder = self.session, self.storage, embedder
        rig.indexer = KnowledgeIndexer(
            self.session, embedder, self.storage, ChunkingConfig(size=300, overlap=50)
        )
        rig.retriever = Retriever(self.session, embedder)
        return rig

    async def project(self, **fields: object) -> Project:
        project = Project(profile=make_profile(), name=f"P-{uuid.uuid4().hex[:6]}", **fields)
        self.session.add(project)
        await self.session.flush()
        return project

    async def document(
        self, project: Project, content: bytes, kind: DocumentKind
    ) -> ProjectDocument:
        from collections.abc import AsyncIterator

        async def body() -> AsyncIterator[bytes]:
            yield content

        staged = await self.storage.stage(body(), max_bytes=10_000_000)
        ext = {DocumentKind.TEXT: ".txt", DocumentKind.MARKDOWN: ".md"}.get(kind, ".pdf")
        doc = ProjectDocument(
            project_id=project.id,
            original_filename=f"notes{ext}",
            stored_path=self.storage.commit(staged, project.id, ext),
            content_type=CONTENT_TYPES[kind],
            size_bytes=staged.size,
            sha256=hashlib.sha256(content).hexdigest(),
        )
        self.session.add(doc)
        await self.session.flush()
        return doc

    async def count(self, **where: object) -> int:
        query = select(func.count()).select_from(ProjectKnowledge)
        for key, value in where.items():
            query = query.where(getattr(ProjectKnowledge, key) == value)
        return int(await self.session.scalar(query) or 0)


@pytest.fixture
def rig(session: AsyncSession, tmp_path: Path) -> Rig:
    return Rig(session, tmp_path, CountingEmbedder())


DOC = b"""# Ledger
The ledger service records every money movement with double-entry bookkeeping.

# Messaging
Services publish events to Kafka. Consumers are idempotent and use an outbox table.

# Deployment
We deploy on Kubernetes with blue-green releases.
"""


async def test_document_is_indexed_and_searchable(rig: Rig) -> None:
    project = await rig.project()
    doc = await rig.document(project, DOC, DocumentKind.MARKDOWN)

    await rig.indexer.process_document(doc.id)

    await rig.session.refresh(doc)
    assert doc.status is DocumentStatus.READY
    assert doc.chunk_count == await rig.count(document_id=doc.id) >= 3
    rows = (await rig.session.scalars(select(ProjectKnowledge))).all()
    assert all(r.embedding_model == rig.embedder.model_id and r.embedded_at for r in rows)
    assert {r.source_ref for r in rows} == {"Ledger", "Messaging", "Deployment"}
    # The embedded text carries context; the stored chunk doesn't.
    assert rig.embedder.embedded[0].startswith("Document: notes.md — Ledger")
    assert not rows[0].content.startswith("Document:")

    hits = await rig.retriever.search(project.id, "kafka idempotent outbox consumers", k=2)
    assert hits[0].source_ref == "Messaging"
    assert hits[0].document_name == "notes.md"
    assert hits[0].score > hits[-1].score or len(hits) == 1


async def test_failed_extraction_marks_document_and_leaves_no_chunks(rig: Rig) -> None:
    project = await rig.project()
    doc = await rig.document(project, b"\x00\x01binary", DocumentKind.TEXT)

    await rig.indexer.process_document(doc.id)

    await rig.session.refresh(doc)
    assert doc.status is DocumentStatus.FAILED
    assert doc.error_message == "File looks binary, not text."
    assert await rig.count(document_id=doc.id) == 0


async def test_reprocessing_replaces_chunks(rig: Rig) -> None:
    project = await rig.project()
    doc = await rig.document(project, DOC, DocumentKind.MARKDOWN)
    await rig.indexer.process_document(doc.id)
    first_ids = set(
        (
            await rig.session.scalars(
                select(ProjectKnowledge.id).where(ProjectKnowledge.document_id == doc.id)
            )
        ).all()
    )
    await rig.indexer.process_document(doc.id)
    second_ids = set(
        (
            await rig.session.scalars(
                select(ProjectKnowledge.id).where(ProjectKnowledge.document_id == doc.id)
            )
        ).all()
    )
    assert first_ids.isdisjoint(second_ids)
    assert len(second_ids) == len(first_ids)


async def test_project_fields_sync_is_incremental(rig: Rig) -> None:
    project = await rig.project(
        overview="Card payments for merchants.",
        architecture="Event-driven microservices on Kafka.",
        technologies=["FastAPI"],
        features=[],
        challenges=[],
    )
    await rig.indexer.sync_project_fields(project.id)
    field_rows = await rig.count(source_type=KnowledgeSourceType.PROJECT_FIELD)
    assert field_rows == 3  # facts, overview, architecture
    assert len(rig.embedder.embedded) == 3

    # No change → nothing re-embedded.
    rig.embedder.embedded.clear()
    await rig.indexer.sync_project_fields(project.id)
    assert rig.embedder.embedded == []

    # Change one field, clear another → only the changed one is embedded; the cleared one is gone.
    project.architecture = "Modular monolith with Postgres outbox."
    project.overview = None
    await rig.session.flush()
    await rig.indexer.sync_project_fields(project.id)
    assert len(rig.embedder.embedded) == 1
    assert "Modular monolith" in rig.embedder.embedded[0]
    refs = set((await rig.session.scalars(select(ProjectKnowledge.source_ref))).all())
    assert refs == {"facts", "architecture"}

    hits = await rig.retriever.search(project.id, "modular monolith outbox", k=1)
    assert hits[0].source_ref == "architecture"
    assert hits[0].source_type is KnowledgeSourceType.PROJECT_FIELD


async def test_retrieval_is_scoped_to_the_project(rig: Rig) -> None:
    mine = await rig.project(
        overview="Kafka streaming platform", features=[], challenges=[], technologies=[]
    )
    theirs = await rig.project(
        overview="Kafka streaming platform", features=[], challenges=[], technologies=[]
    )
    await rig.indexer.sync_project_fields(mine.id)
    await rig.indexer.sync_project_fields(theirs.id)

    hits = await rig.retriever.search(mine.id, "kafka streaming", k=10)
    ids = {h.id for h in hits}
    mine_ids = set(
        (
            await rig.session.scalars(
                select(ProjectKnowledge.id).where(ProjectKnowledge.project_id == mine.id)
            )
        ).all()
    )
    assert ids and ids <= mine_ids


async def test_unembedded_rows_are_not_returned(rig: Rig) -> None:
    project = await rig.project(overview="Kafka", features=[], challenges=[], technologies=[])
    await rig.indexer.sync_project_fields(project.id)
    assert await rig.retriever.search(project.id, "kafka", k=5)
    # Simulate rows whose embedding failed or is still pending.
    from sqlalchemy import update

    await rig.session.execute(
        update(ProjectKnowledge).values(embedding=None, embedding_model=None, embedded_at=None)
    )
    assert await rig.retriever.search(project.id, "kafka", k=5) == []


async def test_vector_is_stored_on_the_row(rig: Rig) -> None:
    project = await rig.project(overview="Kafka", features=[], challenges=[], technologies=[])
    await rig.indexer.sync_project_fields(project.id)
    vectors = (await rig.session.scalars(select(ProjectKnowledge.embedding))).all()
    assert vectors and all(v is not None and len(v) == rig.embedder.dimensions for v in vectors)


async def test_embedding_and_model_must_be_set_together(rig: Rig) -> None:
    from sqlalchemy import update
    from sqlalchemy.exc import IntegrityError

    project = await rig.project(overview="Kafka", features=[], challenges=[], technologies=[])
    await rig.indexer.sync_project_fields(project.id)
    with pytest.raises(IntegrityError):
        async with rig.session.begin_nested():
            await rig.session.execute(update(ProjectKnowledge).values(embedding=None))


async def test_model_change_reembeds_pending_rows(rig: Rig) -> None:
    project = await rig.project(
        overview="Kafka streaming", features=[], challenges=[], technologies=[]
    )
    await rig.indexer.sync_project_fields(project.id)

    upgraded = rig.with_embedder(CountingEmbedder(version="v2"))
    assert await upgraded.retriever.search(project.id, "kafka", k=5) == []  # nothing for v2 yet
    count = await upgraded.indexer.embed_pending()
    assert count == await rig.count()
    assert await upgraded.indexer.embed_pending() == 0  # idempotent
    hits = await upgraded.retriever.search(project.id, "kafka streaming", k=5)
    assert hits and hits[0].source_ref == "overview"
