import asyncio

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import inspect
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncEngine

import app.models  # noqa: F401
from app.db.base import Base
from tests.conftest import alembic_config

pytestmark = pytest.mark.integration


async def test_migrations_match_models(engine: AsyncEngine) -> None:
    """Fails if someone changes a model without writing a migration (or vice versa)."""

    def diff(conn: Connection) -> list[object]:
        ctx = MigrationContext.configure(conn, opts={"compare_type": True})
        return list(compare_metadata(ctx, Base.metadata))

    async with engine.connect() as conn:
        assert await conn.run_sync(diff) == []


async def test_downgrade_to_base_and_upgrade_again(engine: AsyncEngine) -> None:
    cfg = alembic_config()

    def table_names(conn: Connection) -> set[str]:
        return set(inspect(conn).get_table_names()) - {"alembic_version"}

    # Alembic's env runs its own event loop, so execute commands in a worker thread.
    await asyncio.to_thread(command.downgrade, cfg, "base")
    async with engine.connect() as conn:
        assert await conn.run_sync(table_names) == set()

    await asyncio.to_thread(command.upgrade, cfg, "head")
    async with engine.connect() as conn:
        assert await conn.run_sync(table_names) == set(Base.metadata.tables)
