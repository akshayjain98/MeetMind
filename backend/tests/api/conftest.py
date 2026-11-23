"""API tests run the real app (real middleware, real DB commits) against the test database.

Tables are truncated around every test instead of using rollback-only transactions, because the app
manages its own sessions and commits.
"""

from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from asgi_lifespan import LifespanManager
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.config import Settings
from app.db.base import Base
from app.main import create_app

ALLOWED_ORIGIN = "http://localhost:3000"
BASE_URL = "http://localhost"


@pytest.fixture
async def clean_db(engine: AsyncEngine) -> AsyncIterator[None]:
    tables = ", ".join(Base.metadata.tables)

    async def truncate() -> None:
        async with engine.begin() as conn:
            await conn.execute(text(f"TRUNCATE {tables} CASCADE"))

    await truncate()
    yield
    await truncate()


@pytest.fixture
def settings(migrated_database: str, tmp_path: Path) -> Settings:
    return Settings(
        environment="test",
        database_url=migrated_database,
        data_dir=tmp_path,
        secret_key=SecretStr("test-secret-" + "x" * 40),
        allowed_hosts=["localhost", "testserver"],
        allowed_origins=[ALLOWED_ORIGIN],
        log_level="WARNING",
        # Offline, deterministic embeddings, stored in the test database via pgvector.
        embedding_provider="hash",
        embedding_dimensions=256,
        stt_provider="fake",
        llm_provider="fake",
    )


@pytest.fixture
def app(settings: Settings, clean_db: None) -> FastAPI:
    return create_app(settings)


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    async with (
        LifespanManager(app) as manager,
        AsyncClient(transport=ASGITransport(app=manager.app), base_url=BASE_URL) as http,
    ):
        yield http


REGISTRATION = {"username": "Alice", "full_name": "Alice Doe", "password": "correct horse battery"}


async def register(client: AsyncClient) -> dict[str, str]:
    response = await client.post("/api/v1/auth/register", json=REGISTRATION)
    assert response.status_code == 201, response.text
    body: dict[str, str] = response.json()
    return body
