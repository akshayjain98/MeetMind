import uuid
from typing import Any

from fastapi import APIRouter, status

from app.api.deps import OwnedProject, PrepServiceDep
from app.models import PreparedAnswer
from app.schemas.common import ERROR_RESPONSES, ErrorResponse
from app.schemas.prepared import (
    PreparedAnswerRead,
    PreparedCreate,
    PreparedUpdate,
    PrepState,
    SuggestRequest,
)

router = APIRouter(
    prefix="/projects/{project_id}/prep", tags=["interview prep"], responses=ERROR_RESPONSES
)

_NOT_FOUND: dict[int | str, dict[str, Any]] = {
    404: {"model": ErrorResponse, "description": "Project or prepared answer not found"}
}
_CONFLICT: dict[int | str, dict[str, Any]] = {
    **_NOT_FOUND,
    409: {"model": ErrorResponse, "description": "Question already listed, or the list is full"},
}


@router.get("", response_model=PrepState, responses=_NOT_FOUND)
async def get_prep(project: OwnedProject, service: PrepServiceDep) -> PrepState:
    return await service.state(project)


@router.post(
    "/suggest",
    response_model=PrepState,
    status_code=status.HTTP_202_ACCEPTED,
    responses=_NOT_FOUND,
    description="Suggest likely interview questions and write their answers, in the background. "
    "Poll the prep state: `suggesting` turns false once the questions are listed, and each "
    "answer becomes `ready` (or `failed`) on its own.",
)
async def suggest_questions(
    body: SuggestRequest, project: OwnedProject, service: PrepServiceDep
) -> PrepState:
    return await service.suggest(project, body.count)


@router.post(
    "/answers",
    response_model=PreparedAnswerRead,
    status_code=status.HTTP_201_CREATED,
    responses=_CONFLICT,
    description="Add your own question; its answer is written in the background.",
)
async def add_question(
    body: PreparedCreate, project: OwnedProject, service: PrepServiceDep
) -> PreparedAnswer:
    return await service.create(project, body.question)


@router.put(
    "/answers/{prepared_id}",
    response_model=PreparedAnswerRead,
    responses=_NOT_FOUND,
    description="Replace the question and answer. A blank answer is written for you.",
)
async def update_prepared(
    prepared_id: uuid.UUID, body: PreparedUpdate, project: OwnedProject, service: PrepServiceDep
) -> PreparedAnswer:
    return await service.update(project, await service.get(project, prepared_id), body)


@router.post(
    "/answers/{prepared_id}/regenerate",
    response_model=PreparedAnswerRead,
    status_code=status.HTTP_202_ACCEPTED,
    responses=_NOT_FOUND,
)
async def regenerate_prepared(
    prepared_id: uuid.UUID, project: OwnedProject, service: PrepServiceDep
) -> PreparedAnswer:
    return await service.regenerate(project, await service.get(project, prepared_id))


@router.delete(
    "/answers/{prepared_id}", status_code=status.HTTP_204_NO_CONTENT, responses=_NOT_FOUND
)
async def delete_prepared(
    prepared_id: uuid.UUID, project: OwnedProject, service: PrepServiceDep
) -> None:
    await service.delete(await service.get(project, prepared_id))
