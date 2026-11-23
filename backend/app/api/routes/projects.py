from typing import Any

from fastapi import APIRouter, status

from app.api.deps import CurrentProfile, OwnedProject, ProjectServiceDep
from app.models import Project
from app.schemas.common import ERROR_RESPONSES, ErrorResponse
from app.schemas.project import ProjectCreate, ProjectRead, ProjectSummary, ProjectUpdate

router = APIRouter(prefix="/projects", tags=["projects"], responses=ERROR_RESPONSES)

_NOT_FOUND: dict[int | str, dict[str, Any]] = {
    404: {"model": ErrorResponse, "description": "Project not found"}
}
_CONFLICT: dict[int | str, dict[str, Any]] = {
    409: {"model": ErrorResponse, "description": "Duplicate project name"}
}


@router.get("", response_model=list[ProjectSummary])
async def list_projects(profile: CurrentProfile, service: ProjectServiceDep) -> list[Project]:
    return await service.list(profile.id)


@router.post(
    "", response_model=ProjectRead, status_code=status.HTTP_201_CREATED, responses=_CONFLICT
)
async def create_project(
    body: ProjectCreate, profile: CurrentProfile, service: ProjectServiceDep
) -> Project:
    return await service.create(profile.id, body)


@router.get("/{project_id}", response_model=ProjectRead, responses=_NOT_FOUND)
async def get_project(project: OwnedProject) -> Project:
    return project


@router.put("/{project_id}", response_model=ProjectRead, responses={**_NOT_FOUND, **_CONFLICT})
async def update_project(
    body: ProjectUpdate, project: OwnedProject, service: ProjectServiceDep
) -> Project:
    return await service.update(project, body)


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT, responses=_NOT_FOUND)
async def delete_project(project: OwnedProject, service: ProjectServiceDep) -> None:
    await service.delete(project)
