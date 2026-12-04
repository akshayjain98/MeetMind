"""Dependency-injection wiring. Tests override these via ``app.dependency_overrides``.

Long-lived objects (engine, signer, ticket store) are created once in the app factory or lifespan
and live on ``app.state``. Request-scoped objects (session, repositories, services) are built per
request here.
"""

import uuid
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request, WebSocket, WebSocketException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import NotFoundError, UnauthenticatedError
from app.core.security import PasswordHasher, SessionSigner, WebSocketTicketStore
from app.models import Project, UserProfile
from app.prep.worker import PrepWorker
from app.providers.embeddings import EmbeddingProvider
from app.rag.hooks import RagKnowledgeHooks
from app.rag.retriever import Retriever
from app.rag.worker import IngestionWorker
from app.realtime.registry import SessionRegistry
from app.repositories.document import DocumentRepository
from app.repositories.meeting import MeetingRepository
from app.repositories.profile import ProfileRepository
from app.repositories.project import ProjectRepository
from app.services.auth import AuthService
from app.services.documents import DocumentService
from app.services.meeting import MeetingService
from app.services.prep import PrepService
from app.services.profile import ProfileService
from app.services.project import ProjectService
from app.storage.files import LocalFileStorage


def get_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def get_password_hasher(request: Request) -> PasswordHasher:
    hasher: PasswordHasher = request.app.state.password_hasher
    return hasher


def get_session_signer(request: Request) -> SessionSigner:
    signer: SessionSigner = request.app.state.session_signer
    return signer


def get_ws_ticket_store(request: Request) -> WebSocketTicketStore:
    store: WebSocketTicketStore = request.app.state.ws_tickets
    return store


def get_embedder(request: Request) -> EmbeddingProvider:
    embedder: EmbeddingProvider = request.app.state.embedder
    return embedder


def get_file_storage(request: Request) -> LocalFileStorage:
    storage: LocalFileStorage = request.app.state.file_storage
    return storage


def get_ingestion_worker(request: Request) -> IngestionWorker:
    worker: IngestionWorker = request.app.state.ingestion_worker
    return worker


def get_prep_worker(request: Request) -> PrepWorker:
    worker: PrepWorker = request.app.state.prep_worker
    return worker


def get_session_registry(request: Request) -> SessionRegistry:
    registry: SessionRegistry = request.app.state.session_registry
    return registry


SettingsDep = Annotated[Settings, Depends(get_settings)]
EmbedderDep = Annotated[EmbeddingProvider, Depends(get_embedder)]
StorageDep = Annotated[LocalFileStorage, Depends(get_file_storage)]
WorkerDep = Annotated[IngestionWorker, Depends(get_ingestion_worker)]
SignerDep = Annotated[SessionSigner, Depends(get_session_signer)]
TicketStoreDep = Annotated[WebSocketTicketStore, Depends(get_ws_ticket_store)]


async def get_db_session(request: Request) -> AsyncIterator[AsyncSession]:
    """One session per request. Services commit explicitly; anything uncommitted rolls back."""
    async with request.app.state.session_factory() as session:
        yield session


SessionDep = Annotated[AsyncSession, Depends(get_db_session)]


def get_profile_repository(session: SessionDep) -> ProfileRepository:
    return ProfileRepository(session)


def get_project_repository(session: SessionDep) -> ProjectRepository:
    return ProjectRepository(session)


ProfileRepoDep = Annotated[ProfileRepository, Depends(get_profile_repository)]
ProjectRepoDep = Annotated[ProjectRepository, Depends(get_project_repository)]


def get_auth_service(
    session: SessionDep,
    profiles: ProfileRepoDep,
    hasher: Annotated[PasswordHasher, Depends(get_password_hasher)],
) -> AuthService:
    return AuthService(session, profiles, hasher)


AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]


def get_profile_service(session: SessionDep) -> ProfileService:
    return ProfileService(session)


def get_project_service(
    session: SessionDep,
    projects: ProjectRepoDep,
    worker: WorkerDep,
    storage: StorageDep,
) -> ProjectService:
    return ProjectService(session, projects, RagKnowledgeHooks(worker, storage))


def get_document_service(
    session: SessionDep,
    settings: SettingsDep,
    worker: WorkerDep,
    storage: StorageDep,
) -> DocumentService:
    return DocumentService(
        session,
        DocumentRepository(session),
        storage,
        worker,
        max_upload_bytes=settings.max_upload_bytes,
    )


def get_meeting_service(
    session: SessionDep, registry: Annotated[SessionRegistry, Depends(get_session_registry)]
) -> MeetingService:
    return MeetingService(session, MeetingRepository(session), registry)


def get_prep_service(
    session: SessionDep, worker: Annotated[PrepWorker, Depends(get_prep_worker)]
) -> PrepService:
    return PrepService(session, worker)


def get_retriever(session: SessionDep, embedder: EmbedderDep) -> Retriever:
    return Retriever(session, embedder)


ProfileServiceDep = Annotated[ProfileService, Depends(get_profile_service)]
ProjectServiceDep = Annotated[ProjectService, Depends(get_project_service)]
DocumentServiceDep = Annotated[DocumentService, Depends(get_document_service)]
RetrieverDep = Annotated[Retriever, Depends(get_retriever)]
MeetingServiceDep = Annotated[MeetingService, Depends(get_meeting_service)]
PrepServiceDep = Annotated[PrepService, Depends(get_prep_service)]


async def get_current_profile(
    request: Request, settings: SettingsDep, signer: SignerDep, profiles: ProfileRepoDep
) -> UserProfile:
    token = request.cookies.get(settings.session_cookie_name)
    profile_id = signer.unsign(token) if token else None
    profile = await profiles.get(profile_id) if profile_id else None
    if profile is None:
        raise UnauthenticatedError("Authentication required.")
    return profile


CurrentProfile = Annotated[UserProfile, Depends(get_current_profile)]


async def get_owned_project(
    project_id: uuid.UUID, profile: CurrentProfile, projects: ProjectRepoDep
) -> Project:
    """Resolve ``{project_id}`` path params. Anything not owned by the caller is a 404."""
    project = await projects.get_owned(project_id, profile.id)
    if project is None:
        raise NotFoundError("Project not found.")
    return project


OwnedProject = Annotated[Project, Depends(get_owned_project)]


def get_ws_ticket_store_ws(websocket: WebSocket) -> WebSocketTicketStore:
    store: WebSocketTicketStore = websocket.app.state.ws_tickets
    return store


async def get_websocket_profile_id(
    websocket: WebSocket,
    tickets: Annotated[WebSocketTicketStore, Depends(get_ws_ticket_store_ws)],
) -> uuid.UUID:
    """Authenticate a WS upgrade from its ``?ticket=``. Origin is enforced by middleware."""
    ticket = websocket.query_params.get("ticket")
    profile_id = tickets.consume(ticket) if ticket else None
    if profile_id is None:
        raise WebSocketException(code=status.WS_1008_POLICY_VIOLATION, reason="invalid ticket")
    return profile_id


WebSocketProfileId = Annotated[uuid.UUID, Depends(get_websocket_profile_id)]
