import uuid
from typing import Protocol

from app.core.logging import get_logger
from app.rag.vector_store import VectorStore
from app.rag.worker import IngestionWorker
from app.storage.files import LocalFileStorage

logger = get_logger(__name__)


class KnowledgeHooks(Protocol):
    """What project lifecycle changes mean for the knowledge index."""

    def project_changed(self, project_id: uuid.UUID) -> None: ...
    async def project_deleted(self, project_id: uuid.UUID) -> None: ...


class RagKnowledgeHooks:
    def __init__(
        self, worker: IngestionWorker, vectors: VectorStore, storage: LocalFileStorage
    ) -> None:
        self._worker = worker
        self._vectors = vectors
        self._storage = storage

    def project_changed(self, project_id: uuid.UUID) -> None:
        self._worker.enqueue_project_fields(project_id)

    async def project_deleted(self, project_id: uuid.UUID) -> None:
        # Rows are already gone (DB cascade). Clean the derived/external state; failures here
        # leave only unreachable leftovers, so log rather than fail the request.
        try:
            await self._vectors.delete_project(project_id)
        except Exception:
            logger.exception("vector_cleanup_failed", project_id=str(project_id))
        self._storage.delete_project(project_id)
