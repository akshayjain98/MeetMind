import uuid

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import UserProfile


class ProfileRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, profile_id: uuid.UUID) -> UserProfile | None:
        return await self._session.get(UserProfile, profile_id)

    async def get_by_username(self, username: str) -> UserProfile | None:
        return await self._session.scalar(
            select(UserProfile).where(UserProfile.username == username)
        )

    async def any_exists(self) -> bool:
        return bool(await self._session.scalar(select(exists().select_from(UserProfile))))

    def add(self, profile: UserProfile) -> None:
        self._session.add(profile)
