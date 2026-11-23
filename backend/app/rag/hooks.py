import uuid
from typing import Protocol

from app.rag.worker import IngestionWorker
from app.storage.files import LocalFileStorage


class KnowledgeHooks(Protocol):
    """What project lifecycle changes mean for the knowledge index."""

    def project_changed(self, project_id: uuid.UUID) -> None: ...
    async def project_deleted(self, project_id: uuid.UUID) -> None: ...


class RagKnowledgeHooks:
    def __init__(self, worker: IngestionWorker, storage: LocalFileStorage) -> None:
        self._worker = worker
        self._storage = storage

    def project_changed(self, project_id: uuid.UUID) -> None:
        self._worker.enqueue_project_fields(project_id)

    async def project_deleted(self, project_id: uuid.UUID) -> None:
        # Chunks and their vectors are already gone (DB cascade); only uploaded files remain.
        self._storage.delete_project(project_id)
