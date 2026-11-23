"""In-process background worker for ingestion and indexing.

A single consumer processes jobs one at a time. That keeps embedding requests serialized (rate
limits) and avoids two jobs racing on the same project's chunks. Jobs are de-duplicated while
queued. Re-enqueueing during processing is allowed, so the latest edit always gets indexed.
"""

import asyncio
import contextlib
import uuid
from collections.abc import Callable
from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.logging import get_logger
from app.models import DocumentStatus, Project, ProjectDocument
from app.rag.indexer import KnowledgeIndexer

logger = get_logger(__name__)

JobKind = Literal["document", "project_fields", "pending", "recover"]
Job = tuple[JobKind, uuid.UUID | None]


class IngestionWorker:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        make_indexer: Callable[[AsyncSession], KnowledgeIndexer],
    ) -> None:
        self._session_factory = session_factory
        self._make_indexer = make_indexer
        self._queue: asyncio.Queue[Job] = asyncio.Queue()
        self._queued: set[Job] = set()
        self._task: asyncio.Task[None] | None = None

    # ------------------------------------------------------------------ enqueue

    def enqueue_document(self, document_id: uuid.UUID) -> None:
        self._put(("document", document_id))

    def enqueue_project_fields(self, project_id: uuid.UUID) -> None:
        self._put(("project_fields", project_id))

    def enqueue_pending(self) -> None:
        self._put(("pending", None))

    def _put(self, job: Job) -> None:
        if job not in self._queued:
            self._queued.add(job)
            self._queue.put_nowait(job)

    # ------------------------------------------------------------------ lifecycle

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._run(), name="ingestion-worker")

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None

    async def drain(self) -> None:
        """Wait until every queued job has finished (used by tests and shutdown)."""
        await self._queue.join()

    def enqueue_recovery(self) -> None:
        """Schedule startup recovery as a job, so a database that's down at boot never blocks
        or crashes startup. It just logs, and readiness reports the problem."""
        self._put(("recover", None))

    async def _recover(self) -> None:
        """Re-queue work interrupted by a restart: unfinished documents, unembedded chunks,
        and field chunks for every project (cheap when unchanged, thanks to hashing)."""
        async with self._session_factory() as session:
            pending_docs = await session.scalars(
                select(ProjectDocument.id).where(
                    ProjectDocument.status.in_([DocumentStatus.UPLOADED, DocumentStatus.PROCESSING])
                )
            )
            project_ids = await session.scalars(select(Project.id))
            for doc_id in pending_docs:
                self.enqueue_document(doc_id)
            for project_id in project_ids:
                self.enqueue_project_fields(project_id)
        self.enqueue_pending()

    # ------------------------------------------------------------------ loop

    async def _run(self) -> None:
        while True:
            job = await self._queue.get()
            self._queued.discard(job)
            kind, target = job
            try:
                if kind == "recover":
                    await self._recover()
                    continue
                async with self._session_factory() as session:
                    indexer = self._make_indexer(session)
                    if kind == "document" and target is not None:
                        await indexer.process_document(target)
                    elif kind == "project_fields" and target is not None:
                        await indexer.sync_project_fields(target)
                    elif kind == "pending":
                        await indexer.embed_pending()
            except asyncio.CancelledError:
                raise
            except Exception:
                # Never let one bad job kill the worker.
                logger.exception("ingestion_job_failed", kind=kind, target=str(target))
            finally:
                self._queue.task_done()
