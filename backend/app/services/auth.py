import asyncio

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ConflictError, UnauthenticatedError
from app.core.logging import get_logger
from app.core.security import PasswordHasher
from app.models import UserProfile
from app.repositories.profile import ProfileRepository
from app.schemas.auth import LoginRequest, RegisterRequest

logger = get_logger(__name__)

# Arbitrary constant key for the transaction-scoped advisory lock that serializes registration.
_REGISTRATION_LOCK_KEY = 0x4D4D_0001

_INVALID_CREDENTIALS = "Invalid username or password."


class AuthService:
    def __init__(
        self, session: AsyncSession, profiles: ProfileRepository, hasher: PasswordHasher
    ) -> None:
        self._session = session
        self._profiles = profiles
        self._hasher = hasher

    async def is_registered(self) -> bool:
        return await self._profiles.any_exists()

    async def register(self, data: RegisterRequest) -> UserProfile:
        """Create the single local account. Fails if any account already exists.

        The advisory lock makes check-then-insert atomic across concurrent requests.
        """
        await self._session.execute(select(func.pg_advisory_xact_lock(_REGISTRATION_LOCK_KEY)))
        if await self._profiles.any_exists():
            raise ConflictError("A local account already exists. Log in instead.")

        # Argon2 is deliberately CPU-heavy, so keep it off the event loop.
        password_hash = await asyncio.to_thread(self._hasher.hash, data.password)
        profile = UserProfile(
            username=data.username, full_name=data.full_name, password_hash=password_hash
        )
        self._profiles.add(profile)
        await self._session.commit()
        logger.info("account_registered", profile_id=str(profile.id))
        return profile

    async def authenticate(self, data: LoginRequest) -> UserProfile:
        profile = await self._profiles.get_by_username(data.username)
        if profile is None:
            await asyncio.to_thread(self._hasher.burn_time, data.password)
            logger.info("login_failed", reason="unknown_user")
            raise UnauthenticatedError(_INVALID_CREDENTIALS)

        ok = await asyncio.to_thread(self._hasher.verify, profile.password_hash, data.password)
        if not ok:
            logger.info("login_failed", reason="bad_password", profile_id=str(profile.id))
            raise UnauthenticatedError(_INVALID_CREDENTIALS)

        logger.info("login_succeeded", profile_id=str(profile.id))
        return profile
