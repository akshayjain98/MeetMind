"""One-off: copy embeddings from the old ChromaDB index into ``project_knowledge.embedding``.

ChromaDB is no longer a dependency, so run this with it pulled in temporarily, after
``alembic upgrade head`` (revision 0003) and before starting the app:

    uv run --with 'chromadb>=1.5.9' python -m scripts.migrate_chroma_to_pgvector [--chroma-dir DIR]

Chroma vector ids were the ``project_knowledge`` row ids, and each collection recorded the
embedding ``model_id`` in its metadata, so every vector goes back onto its own row with its own
model id. It's idempotent: only rows with no embedding yet are filled. Rows it can't fill (no
matching vector) stay unembedded, and the ingestion worker re-embeds them at startup. The Chroma
directory is only read, never changed.
"""

import argparse
import asyncio
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.core.config import get_settings
from app.models import ProjectKnowledge

COLLECTION_PREFIX = "knowledge_"
PAGE = 500

Collections = list[tuple[str, list[tuple[uuid.UUID, list[float]]]]]


def read_chroma(path: Path) -> Collections:
    """Return ``(model_id, [(row_id, vector), ...])`` for each MeetMind collection."""
    try:
        import chromadb
        from chromadb.config import Settings as ChromaSettings
    except ImportError as exc:  # pragma: no cover - guidance only
        raise SystemExit(
            "chromadb isn't installed. Run with: uv run --with 'chromadb>=1.5.9' "
            "python -m scripts.migrate_chroma_to_pgvector"
        ) from exc

    client = chromadb.PersistentClient(
        path=str(path), settings=ChromaSettings(anonymized_telemetry=False, allow_reset=False)
    )
    out = []
    for listed in client.list_collections():
        if not listed.name.startswith(COLLECTION_PREFIX):
            continue
        collection = client.get_collection(listed.name, embedding_function=None)
        model_id = (collection.metadata or {}).get("model_id")
        if not isinstance(model_id, str):
            print(f"skip {listed.name}: no model_id metadata")
            continue
        items: list[tuple[uuid.UUID, list[float]]] = []
        offset = 0
        while True:
            page: Any = collection.get(include=["embeddings"], limit=PAGE, offset=offset)
            if not page["ids"]:
                break
            for raw_id, vector in zip(page["ids"], page["embeddings"], strict=True):
                items.append((uuid.UUID(raw_id), [float(x) for x in vector]))
            offset += len(page["ids"])
        out.append((model_id, items))
    return out


async def migrate(collections: Collections) -> None:
    settings = get_settings()
    current_model = f"{settings.embedding_provider}:{settings.embedding_model}"
    # The current model's collection goes first, so it wins if a row appears in several.
    collections.sort(key=lambda c: not c[0].startswith(current_model + "@"))

    engine = create_async_engine(settings.database_url)
    now = datetime.now(UTC)
    try:
        async with AsyncSession(engine) as session:
            for model_id, items in collections:
                filled = 0
                for row_id, vector in items:
                    result = await session.execute(
                        update(ProjectKnowledge)
                        .where(ProjectKnowledge.id == row_id, ProjectKnowledge.embedding.is_(None))
                        .values(embedding=vector, embedding_model=model_id, embedded_at=now)
                    )
                    filled += result.rowcount  # type: ignore[attr-defined]
                print(
                    f"{model_id}: {len(items)} vectors in Chroma, {filled} copied, "
                    f"{len(items) - filled} skipped (row gone or already embedded)"
                )
            await session.commit()

            total = await session.scalar(select(func.count()).select_from(ProjectKnowledge))
            missing = await session.scalar(
                select(func.count())
                .select_from(ProjectKnowledge)
                .where(ProjectKnowledge.embedding.is_(None))
            )
            print(f"project_knowledge: {total} rows, {missing} without an embedding")
            if missing:
                print("Rows without an embedding are re-embedded by the worker at app startup.")
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--chroma-dir",
        type=Path,
        default=None,
        help="Chroma persistence directory (default: <MEETMIND_DATA_DIR>/chroma)",
    )
    args = parser.parse_args()
    chroma_dir = args.chroma_dir or Path(get_settings().data_dir) / "chroma"
    if not chroma_dir.exists():
        raise SystemExit(f"No Chroma directory at {chroma_dir}")
    asyncio.run(migrate(read_chroma(chroma_dir)))


if __name__ == "__main__":
    main()
