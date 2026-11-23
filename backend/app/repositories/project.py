import uuid

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Project


class ProjectRepository:
    """Every read is scoped by owner; there is intentionally no unscoped ``get``.

    Project-level authorization lives here: a project owned by someone else looks exactly like a
    project that doesn't exist, so callers return 404 and never leak existence.
    """

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_owned(self, project_id: uuid.UUID, owner_id: uuid.UUID) -> Project | None:
        return await self._session.scalar(
            select(Project).where(Project.id == project_id, Project.profile_id == owner_id)
        )

    async def list_owned(self, owner_id: uuid.UUID) -> list[Project]:
        result = await self._session.scalars(
            select(Project).where(Project.profile_id == owner_id).order_by(Project.created_at)
        )
        return list(result)

    async def name_taken(
        self, owner_id: uuid.UUID, name: str, *, exclude_id: uuid.UUID | None = None
    ) -> bool:
        query = select(Project.id).where(Project.profile_id == owner_id, Project.name == name)
        if exclude_id is not None:
            query = query.where(Project.id != exclude_id)
        return bool(await self._session.scalar(select(exists(query))))

    def add(self, project: Project) -> None:
        self._session.add(project)

    async def delete(self, project: Project) -> None:
        await self._session.delete(project)
