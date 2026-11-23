import uuid
from typing import Annotated, Any

from fastapi import APIRouter, File, UploadFile, status

from app.api.deps import DocumentServiceDep, OwnedProject, RetrieverDep, SettingsDep
from app.models import ProjectDocument
from app.rag.extraction import ALLOWED_EXTENSIONS
from app.rag.retriever import RetrievedChunk
from app.schemas.common import ERROR_RESPONSES, ErrorResponse
from app.schemas.document import DocumentRead, SearchHit, SearchRequest

router = APIRouter(prefix="/projects/{project_id}", tags=["documents"], responses=ERROR_RESPONSES)

_NOT_FOUND: dict[int | str, dict[str, Any]] = {
    404: {"model": ErrorResponse, "description": "Project or document not found"}
}
_UPLOAD_ERRORS: dict[int | str, dict[str, Any]] = {
    **_NOT_FOUND,
    409: {"model": ErrorResponse, "description": "Same file already uploaded to this project"},
    413: {"model": ErrorResponse, "description": "File too large"},
    415: {"model": ErrorResponse, "description": "Unsupported file type"},
}


@router.get("/documents", response_model=list[DocumentRead], responses=_NOT_FOUND)
async def list_documents(
    project: OwnedProject, service: DocumentServiceDep
) -> list[ProjectDocument]:
    return await service.list(project)


@router.post(
    "/documents",
    response_model=DocumentRead,
    status_code=status.HTTP_201_CREATED,
    responses=_UPLOAD_ERRORS,
    description=f"Upload project documentation ({', '.join(ALLOWED_EXTENSIONS)}). "
    "Processing (extraction, chunking, embedding) continues in the background; poll the "
    "document's status.",
)
async def upload_document(
    project: OwnedProject,
    service: DocumentServiceDep,
    file: Annotated[UploadFile, File(description="The document")],
) -> ProjectDocument:
    return await service.upload(project, file)


@router.get("/documents/{document_id}", response_model=DocumentRead, responses=_NOT_FOUND)
async def get_document(
    document_id: uuid.UUID, project: OwnedProject, service: DocumentServiceDep
) -> ProjectDocument:
    return await service.get(project, document_id)


@router.post(
    "/documents/{document_id}/reprocess",
    response_model=DocumentRead,
    status_code=status.HTTP_202_ACCEPTED,
    responses=_NOT_FOUND,
)
async def reprocess_document(
    document_id: uuid.UUID, project: OwnedProject, service: DocumentServiceDep
) -> ProjectDocument:
    return await service.reprocess(await service.get(project, document_id))


@router.delete(
    "/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT, responses=_NOT_FOUND
)
async def delete_document(
    document_id: uuid.UUID, project: OwnedProject, service: DocumentServiceDep
) -> None:
    await service.delete(await service.get(project, document_id))


@router.post("/search", response_model=list[SearchHit], responses=_NOT_FOUND)
async def search_knowledge(
    body: SearchRequest, project: OwnedProject, retriever: RetrieverDep, settings: SettingsDep
) -> list[RetrievedChunk]:
    """Semantic search over this project's documents and fields (verifies what the copilot
    will be able to find)."""
    return await retriever.search(project.id, body.query, k=body.k or settings.rag_top_k)
