from fastapi import APIRouter, Response, status

from app.api.deps import (
    AuthServiceDep,
    CurrentProfile,
    SettingsDep,
    SignerDep,
    TicketStoreDep,
)
from app.core.config import Settings
from app.core.security import SessionSigner
from app.models import UserProfile
from app.schemas.auth import (
    AuthStatus,
    LoginRequest,
    ProfileSummary,
    RegisterRequest,
    WebSocketTicket,
)
from app.schemas.common import ERROR_RESPONSES, ErrorResponse

router = APIRouter(prefix="/auth", tags=["auth"], responses=ERROR_RESPONSES)


def _set_session_cookie(
    response: Response, profile: UserProfile, settings: Settings, signer: SessionSigner
) -> None:
    response.set_cookie(
        key=settings.session_cookie_name,
        value=signer.sign(profile.id),
        max_age=settings.session_max_age_seconds,
        httponly=True,
        samesite="strict",
        secure=settings.session_cookie_secure,
        path="/",
    )


@router.get("/status", response_model=AuthStatus)
async def auth_status(auth: AuthServiceDep) -> AuthStatus:
    return AuthStatus(registered=await auth.is_registered())


@router.post(
    "/register",
    response_model=ProfileSummary,
    status_code=status.HTTP_201_CREATED,
    responses={409: {"model": ErrorResponse, "description": "Account already exists"}},
)
async def register(
    body: RegisterRequest,
    response: Response,
    auth: AuthServiceDep,
    settings: SettingsDep,
    signer: SignerDep,
) -> UserProfile:
    profile = await auth.register(body)
    _set_session_cookie(response, profile, settings, signer)
    return profile


@router.post("/login", response_model=ProfileSummary)
async def login(
    body: LoginRequest,
    response: Response,
    auth: AuthServiceDep,
    settings: SettingsDep,
    signer: SignerDep,
) -> UserProfile:
    profile = await auth.authenticate(body)
    _set_session_cookie(response, profile, settings, signer)
    return profile


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(response: Response, settings: SettingsDep) -> None:
    response.delete_cookie(
        key=settings.session_cookie_name,
        path="/",
        httponly=True,
        samesite="strict",
        secure=settings.session_cookie_secure,
    )


@router.get("/me", response_model=ProfileSummary)
async def me(profile: CurrentProfile) -> UserProfile:
    return profile


@router.post("/ws-ticket", response_model=WebSocketTicket)
async def issue_ws_ticket(profile: CurrentProfile, tickets: TicketStoreDep) -> WebSocketTicket:
    """Single-use ticket for authenticating a WebSocket upgrade within a few seconds."""
    return WebSocketTicket(ticket=tickets.issue(profile.id), expires_in_seconds=tickets.ttl_seconds)
