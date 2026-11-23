from fastapi import APIRouter

from app.api.deps import CurrentProfile, ProfileServiceDep
from app.models import UserProfile
from app.schemas.common import ERROR_RESPONSES
from app.schemas.profile import ProfileRead, ProfileUpdate

router = APIRouter(prefix="/profile", tags=["profile"], responses=ERROR_RESPONSES)


@router.get("", response_model=ProfileRead)
async def get_profile(profile: CurrentProfile) -> UserProfile:
    return profile


@router.put("", response_model=ProfileRead)
async def update_profile(
    body: ProfileUpdate, profile: CurrentProfile, service: ProfileServiceDep
) -> UserProfile:
    return await service.update(profile, body)
