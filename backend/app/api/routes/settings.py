from fastapi import APIRouter

from app.api.deps import CurrentProfile, SessionDep
from app.core.logging import get_logger
from app.schemas.common import ERROR_RESPONSES
from app.schemas.settings import CopilotSettings, load_settings

router = APIRouter(prefix="/settings", tags=["settings"], responses=ERROR_RESPONSES)
logger = get_logger(__name__)


@router.get("", response_model=CopilotSettings)
async def read_settings(profile: CurrentProfile) -> CopilotSettings:
    return load_settings(profile.copilot_settings)


@router.put("", response_model=CopilotSettings)
async def save_settings(
    body: CopilotSettings, profile: CurrentProfile, db: SessionDep
) -> CopilotSettings:
    profile.copilot_settings = body.model_dump(mode="json")
    await db.commit()
    logger.info("copilot_settings_updated", profile_id=str(profile.id), **body.model_dump())
    return body
