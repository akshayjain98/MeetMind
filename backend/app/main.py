"""Application factory. Run with:

uv run uvicorn --factory app.main:create_app --host 127.0.0.1 --port 8000
"""

import re
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api.router import api_router
from app.copilot.answerer import AnswerGenerator
from app.copilot.copilot import Copilot
from app.copilot.detector import QuestionDetector
from app.core.config import Settings, get_settings
from app.core.errors import register_error_handlers
from app.core.logging import configure_logging, get_logger
from app.core.middleware import (
    MaxBodySizeMiddleware,
    OriginCheckMiddleware,
    RequestContextMiddleware,
)
from app.core.security import (
    PasswordHasher,
    SessionSigner,
    WebSocketTicketStore,
    resolve_secret_key,
)
from app.db.session import create_engine, create_session_factory
from app.prep.matcher import PreparedMatcher
from app.prep.worker import PrepWorker
from app.providers.embeddings import build_embedding_provider
from app.providers.embeddings.cache import CachedQueryEmbedder
from app.providers.gemini_client import build_gemini_client
from app.providers.llm import build_llm
from app.rag.indexer import ChunkingConfig, KnowledgeIndexer
from app.rag.retriever import RetrievedChunk, Retriever
from app.rag.worker import IngestionWorker
from app.realtime.audio import AudioConsumer, EmitFn
from app.realtime.registry import SessionRegistry
from app.storage.files import LocalFileStorage
from app.stt.consumer import TranscriptionConsumer
from app.stt.factory import build_transcriber
from app.stt.segmenter import SegmenterConfig

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings: Settings = app.state.settings
    engine = create_engine(settings.database_url, echo=settings.database_echo)
    session_factory = create_session_factory(engine)
    app.state.engine = engine
    app.state.session_factory = session_factory

    # One connection pool for every Gemini call (see gemini_client.py).
    gemini = build_gemini_client(settings)
    embedder = build_embedding_provider(settings, gemini)
    storage: LocalFileStorage = app.state.file_storage
    chunking = ChunkingConfig(size=settings.rag_chunk_size, overlap=settings.rag_chunk_overlap)
    worker = IngestionWorker(
        session_factory,
        lambda session: KnowledgeIndexer(session, embedder, storage, chunking),
    )
    transcriber = build_transcriber(settings, gemini)
    segmenter_config = SegmenterConfig(
        silence_ms=settings.stt_silence_ms,
        max_utterance_ms=settings.stt_max_utterance_ms,
        pause_ms=settings.stt_pause_ms,
        interim_interval_ms=settings.stt_partial_interval_ms,
    )
    app.state.transcriber = transcriber
    # Live audio consumers, created per meeting connection.
    llm = build_llm(settings, gemini)
    app.state.llm = llm
    detector = QuestionDetector(llm)

    # Live lookups embed the interviewer's turn for evidence and for prepared answers at once:
    # one shared request.
    live_embedder = CachedQueryEmbedder(embedder)

    async def retrieve(project_id: uuid.UUID, query: str) -> list[RetrievedChunk]:
        async with session_factory() as db:
            retriever = Retriever(db, live_embedder)
            return await retriever.search(project_id, query, k=settings.rag_top_k)

    generator = AnswerGenerator(llm, retrieve)
    matcher = PreparedMatcher(
        session_factory, live_embedder, min_score=settings.copilot_prepared_min_score
    )
    prep_worker = PrepWorker(session_factory, llm, embedder, generator)

    def consumers(meeting_id: uuid.UUID, emit: EmitFn) -> list[AudioConsumer]:
        copilot = Copilot(
            meeting_id,
            emit,
            session_factory,
            detector,
            generator,
            llm_model_id=llm.model_id,
            turn_gap_ms=settings.copilot_turn_gap_ms,
            match_prepared=matcher.match,
            speculate=settings.copilot_speculate,
        )
        transcription = TranscriptionConsumer(
            meeting_id,
            emit,
            transcriber,
            session_factory,
            segmenter_config=segmenter_config,
            partials=settings.stt_partials,
            listener=copilot,
        )
        return [transcription, copilot]

    app.state.audio_consumer_factory = consumers
    app.state.embedder = embedder
    app.state.ingestion_worker = worker
    app.state.prep_worker = prep_worker

    worker.start()
    worker.enqueue_recovery()
    prep_worker.start()
    prep_worker.enqueue_recovery()
    logger.info("startup", environment=settings.environment, embedding_model=embedder.model_id)
    try:
        yield
    finally:
        await worker.stop()
        await prep_worker.stop()
        if gemini is not None:
            await gemini.aio.aclose()
        await engine.dispose()
        logger.info("shutdown")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings)

    app = FastAPI(
        title="MeetMind API",
        version="0.1.0",
        lifespan=lifespan,
        # No interactive docs in production; the schema stays available for client codegen.
        docs_url=None if settings.is_production else "/docs",
        redoc_url=None,
        openapi_url="/api/v1/openapi.json",
    )

    app.state.settings = settings
    app.state.password_hasher = PasswordHasher()
    app.state.session_signer = SessionSigner(
        resolve_secret_key(settings), settings.session_max_age_seconds
    )
    app.state.ws_tickets = WebSocketTicketStore(settings.ws_ticket_ttl_seconds)
    app.state.file_storage = LocalFileStorage(settings.data_dir)
    app.state.session_registry = SessionRegistry()

    register_error_handlers(app)

    # Starlette applies the last-added middleware outermost. Resulting order, outer → inner:
    # RequestContext → TrustedHost → CORS → OriginCheck → MaxBodySize → routes
    upload_route = re.compile(r"/api/v1/projects/[^/]+/documents")
    app.add_middleware(
        MaxBodySizeMiddleware,
        max_bytes=settings.max_request_body_bytes,
        # Multipart framing adds a little on top of the file itself.
        overrides=[("POST", upload_route, settings.max_upload_bytes + 64_000)],
    )
    app.add_middleware(OriginCheckMiddleware, allowed_origins=settings.allowed_origins)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["content-type", "x-request-id"],
        expose_headers=["x-request-id"],
    )
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts)
    app.add_middleware(RequestContextMiddleware)

    app.include_router(api_router)
    return app
