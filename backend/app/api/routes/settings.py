from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import select

from app.api.deps import CurrentProfile, SessionDep, get_prep_worker
from app.core.logging import get_logger
from app.models import Project
from app.prep.worker import PrepWorker
from app.schemas.common import ERROR_RESPONSES
from app.schemas.settings import CopilotSettings, CopilotSettingsUpdate, load_settings

router = APIRouter(prefix="/settings", tags=["settings"], responses=ERROR_RESPONSES)
logger = get_logger(__name__)


@router.get("", response_model=CopilotSettings)
async def read_settings(profile: CurrentProfile) -> CopilotSettings:
    return load_settings(profile.copilot_settings)


@router.patch("", response_model=CopilotSettings)
async def save_settings(
    body: CopilotSettingsUpdate,
    profile: CurrentProfile,
    db: SessionDep,
    prep: Annotated[PrepWorker, Depends(get_prep_worker)],
) -> CopilotSettings:
    """Change the settings given; the rest keep their saved values."""
    current = load_settings(profile.copilot_settings)
    updated = current.model_copy(update=body.model_dump(exclude_unset=True))
    profile.copilot_settings = updated.model_dump(mode="json")
    await db.commit()
    logger.info("copilot_settings_updated", profile_id=str(profile.id), **updated.model_dump())
    if updated.answer_style != current.answer_style:
        # Prepared answers were written in the old style: rewrite them in the new one.
        for project_id in await db.scalars(
            select(Project.id).where(Project.profile_id == profile.id)
        ):
            prep.process(project_id)
    return updated
