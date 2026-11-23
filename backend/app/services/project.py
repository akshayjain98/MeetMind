import uuid

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ConflictError
from app.core.logging import get_logger
from app.models import Project
from app.rag.hooks import KnowledgeHooks
from app.repositories.project import ProjectRepository
from app.schemas.project import ProjectCreate, ProjectUpdate

logger = get_logger(__name__)


def _duplicate_name(name: str) -> ConflictError:
    return ConflictError(f"You already have a project named '{name}'.")


class ProjectService:
    def __init__(
        self, session: AsyncSession, projects: ProjectRepository, knowledge: KnowledgeHooks
    ) -> None:
        self._session = session
        self._projects = projects
        self._knowledge = knowledge

    async def list(self, owner_id: uuid.UUID) -> list[Project]:
        return await self._projects.list_owned(owner_id)

    async def create(self, owner_id: uuid.UUID, data: ProjectCreate) -> Project:
        if await self._projects.name_taken(owner_id, data.name):
            raise _duplicate_name(data.name)
        project = Project(profile_id=owner_id, **data.model_dump(mode="json"))
        self._projects.add(project)
        await self._commit(data.name)
        await self._session.refresh(project)
        logger.info("project_created", project_id=str(project.id))
        self._knowledge.project_changed(project.id)
        return project

    async def update(self, project: Project, data: ProjectUpdate) -> Project:
        if await self._projects.name_taken(project.profile_id, data.name, exclude_id=project.id):
            raise _duplicate_name(data.name)
        for field, value in data.model_dump(mode="json").items():
            setattr(project, field, value)
        await self._commit(data.name)
        await self._session.refresh(project)
        logger.info("project_updated", project_id=str(project.id))
        self._knowledge.project_changed(project.id)
        return project

    async def delete(self, project: Project) -> None:
        # ON DELETE CASCADE removes documents, knowledge chunks (with their vectors), meetings,
        # transcripts and answers; the hook then removes uploaded files.
        project_id = project.id
        await self._projects.delete(project)
        await self._session.commit()
        await self._knowledge.project_deleted(project_id)
        logger.info("project_deleted", project_id=str(project_id))

    async def _commit(self, name: str) -> None:
        # The pre-check gives a friendly error; the unique constraint still guards races.
        try:
            await self._session.commit()
        except IntegrityError as exc:
            await self._session.rollback()
            raise _duplicate_name(name) from exc
