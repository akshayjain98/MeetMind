import asyncio

from fastapi import APIRouter
from sqlalchemy import text

from app.api.deps import SessionDep
from app.core.errors import AppError
from app.core.logging import get_logger
from app.schemas.health import HealthStatus, ReadinessStatus

router = APIRouter(prefix="/health", tags=["health"])
logger = get_logger(__name__)


class ServiceUnavailableError(AppError):
    status_code = 503
    code = "service_unavailable"


@router.get("", response_model=HealthStatus, summary="Liveness")
async def liveness() -> HealthStatus:
    return HealthStatus()


@router.get("/ready", response_model=ReadinessStatus, summary="Readiness (checks database)")
async def readiness(session: SessionDep) -> ReadinessStatus:
    try:
        async with asyncio.timeout(2):
            await session.execute(text("SELECT 1"))
    except Exception as exc:
        logger.warning("readiness_db_failed", error_type=type(exc).__name__)
        raise ServiceUnavailableError("Database unavailable.") from exc
    return ReadinessStatus()
