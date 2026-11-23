"""Create (if needed) and fully reset a database: downgrade to base, then upgrade to head.

    uv run python -m scripts.reset_db postgresql+asyncpg://.../meetmind_e2e

Destructive. Refuses databases whose name doesn't end in ``_test`` or ``_e2e`` unless ``--force``.
"""

import argparse
import asyncio
import sys
from pathlib import Path

import asyncpg
from alembic import command
from alembic.config import Config
from sqlalchemy.engine import make_url

BACKEND_DIR = Path(__file__).resolve().parents[1]
SAFE_SUFFIXES = ("_test", "_e2e")


async def ensure_database(url: str) -> None:
    parsed = make_url(url)
    conn = await asyncpg.connect(
        user=parsed.username,
        password=parsed.password,
        host=parsed.host,
        port=parsed.port,
        database="postgres",
    )
    try:
        exists = await conn.fetchval(
            "SELECT 1 FROM pg_database WHERE datname = $1", parsed.database
        )
        if not exists:
            # Identifier can't be parameterized; it's validated against SAFE_SUFFIXES/--force and
            # quoted here.
            await conn.execute(f'CREATE DATABASE "{parsed.database}"')
    finally:
        await conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database_url")
    parser.add_argument("--force", action="store_true", help="allow any database name")
    args = parser.parse_args()

    name = make_url(args.database_url).database or ""
    if not args.force and not name.endswith(SAFE_SUFFIXES):
        sys.exit(f"refusing to reset '{name}': name must end with {SAFE_SUFFIXES} (or --force)")
    if '"' in name:
        sys.exit("invalid database name")

    asyncio.run(ensure_database(args.database_url))
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", args.database_url)
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    print(f"reset {name}: migrated to head")


if __name__ == "__main__":
    main()
