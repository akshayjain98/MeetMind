import re
import unicodedata
import uuid
from collections.abc import AsyncIterator
from pathlib import PurePosixPath

from fastapi import UploadFile
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError, ConflictError, NotFoundError
from app.core.logging import get_logger
from app.models import DocumentStatus, Project, ProjectDocument
from app.rag.extraction import CONTENT_TYPES, detect_kind
from app.rag.vector_store import VectorStore
from app.rag.worker import IngestionWorker
from app.repositories.document import DocumentRepository
from app.storage.files import LocalFileStorage

logger = get_logger(__name__)

_READ_CHUNK = 1024 * 1024
_UNSAFE_NAME_CHARS = re.compile(r"[\x00-\x1f\x7f]")


class EmptyFileError(AppError):
    status_code = 422
    code = "empty_file"


def display_filename(raw: str | None) -> str:
    """Client filename, made safe for display only. It is never used as a path."""
    name = PurePosixPath((raw or "").replace("\\", "/")).name
    name = _UNSAFE_NAME_CHARS.sub("", unicodedata.normalize("NFC", name)).strip()
    if len(name) > 255:
        stem, dot, ext = name.rpartition(".")
        name = (stem[: 250 - len(ext)] + dot + ext) if dot and len(ext) <= 10 else name[:255]
    return name or "document"


class DocumentService:
    def __init__(
        self,
        session: AsyncSession,
        documents: DocumentRepository,
        storage: LocalFileStorage,
        vectors: VectorStore,
        worker: IngestionWorker,
        max_upload_bytes: int,
    ) -> None:
        self._session = session
        self._documents = documents
        self._storage = storage
        self._vectors = vectors
        self._worker = worker
        self._max_bytes = max_upload_bytes

    async def list(self, project: Project) -> list[ProjectDocument]:
        return await self._documents.list_for_project(project.id)

    async def get(self, project: Project, document_id: uuid.UUID) -> ProjectDocument:
        doc = await self._documents.get_for_project(document_id, project.id)
        if doc is None:
            raise NotFoundError("Document not found.")
        return doc

    async def upload(self, project: Project, file: UploadFile) -> ProjectDocument:
        filename = display_filename(file.filename)
        staged = await self._storage.stage(_read_chunks(file), max_bytes=self._max_bytes)
        try:
            if staged.size == 0:
                raise EmptyFileError("The file is empty.")
            kind, extension = detect_kind(filename, staged.head)  # raises 415
            if await self._documents.sha_exists(project.id, staged.sha256):
                raise ConflictError("This file has already been uploaded to this project.")
            stored_path = self._storage.commit(staged, project.id, extension)
        except BaseException:
            self._storage.discard(staged)
            raise

        document = ProjectDocument(
            project_id=project.id,
            original_filename=filename,
            stored_path=stored_path,
            content_type=CONTENT_TYPES[kind],
            size_bytes=staged.size,
            sha256=staged.sha256,
            status=DocumentStatus.UPLOADED,
        )
        self._documents.add(document)
        try:
            await self._session.commit()
        except IntegrityError as exc:  # concurrent duplicate upload
            await self._session.rollback()
            self._storage.delete(stored_path)
            raise ConflictError("This file has already been uploaded to this project.") from exc
        await self._session.refresh(document)
        logger.info(
            "document_uploaded",
            document_id=str(document.id),
            project_id=str(project.id),
            kind=kind.value,
            size=staged.size,
        )
        self._worker.enqueue_document(document.id)
        return document

    async def reprocess(self, document: ProjectDocument) -> ProjectDocument:
        document.status, document.error_message = DocumentStatus.UPLOADED, None
        await self._session.commit()
        await self._session.refresh(document)
        self._worker.enqueue_document(document.id)
        return document

    async def delete(self, document: ProjectDocument) -> None:
        stored_path, document_id = document.stored_path, document.id
        await self._documents.delete(document)  # cascades to its knowledge chunks
        await self._session.commit()
        await self._vectors.delete_document(document_id)
        self._storage.delete(stored_path)
        logger.info("document_deleted", document_id=str(document_id))


async def _read_chunks(file: UploadFile) -> AsyncIterator[bytes]:
    while chunk := await file.read(_READ_CHUNK):
        yield chunk
