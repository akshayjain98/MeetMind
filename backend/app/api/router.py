from fastapi import APIRouter

from app.api.routes import (
    auth,
    documents,
    health,
    meetings,
    prep,
    profile,
    projects,
    settings,
)

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(profile.router)
api_router.include_router(settings.router)
api_router.include_router(projects.router)
api_router.include_router(documents.router)
api_router.include_router(prep.router)
api_router.include_router(meetings.router)
