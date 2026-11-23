from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.models import UserProfile
from app.schemas.profile import ProfileUpdate

logger = get_logger(__name__)


class ProfileService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def update(self, profile: UserProfile, data: ProfileUpdate) -> UserProfile:
        # mode="json" so nested models become plain JSON for the JSONB columns.
        for field, value in data.model_dump(mode="json").items():
            setattr(profile, field, value)
        await self._session.commit()
        # updated_at is set by the database (onupdate=now()), so reload it.
        await self._session.refresh(profile)
        logger.info("profile_updated", profile_id=str(profile.id))
        return profile
