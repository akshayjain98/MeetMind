import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ProjectDocument


class DocumentRepository:
    """Documents are always looked up through their (already authorized) project."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_for_project(self, project_id: uuid.UUID) -> list[ProjectDocument]:
        result = await self._session.scalars(
            select(ProjectDocument)
            .where(ProjectDocument.project_id == project_id)
            .order_by(ProjectDocument.created_at)
        )
        return list(result)

    async def get_for_project(
        self, document_id: uuid.UUID, project_id: uuid.UUID
    ) -> ProjectDocument | None:
        return await self._session.scalar(
            select(ProjectDocument).where(
                ProjectDocument.id == document_id, ProjectDocument.project_id == project_id
            )
        )

    async def sha_exists(self, project_id: uuid.UUID, sha256: str) -> bool:
        found = await self._session.scalar(
            select(ProjectDocument.id).where(
                ProjectDocument.project_id == project_id, ProjectDocument.sha256 == sha256
            )
        )
        return found is not None

    def add(self, document: ProjectDocument) -> None:
        self._session.add(document)

    async def delete(self, document: ProjectDocument) -> None:
        await self._session.delete(document)
