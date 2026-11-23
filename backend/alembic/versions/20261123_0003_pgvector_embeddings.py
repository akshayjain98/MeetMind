"""store embeddings in Postgres with pgvector (replaces ChromaDB)

Adds a dimensionless ``vector`` column to ``project_knowledge``. Existing rows had their vectors
in ChromaDB, so they are marked unembedded here; ``scripts/migrate_chroma_to_pgvector.py`` copies
the old vectors back in, and anything it can't fill is re-embedded by the worker at startup.

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-23 14:35:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import VECTOR

revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.add_column("project_knowledge", sa.Column("embedding", VECTOR(), nullable=True))
    op.execute("UPDATE project_knowledge SET embedding_model = NULL, embedded_at = NULL")
    op.create_check_constraint(
        op.f("ck_project_knowledge_embedding_matches_model"),
        "project_knowledge",
        "(embedding IS NULL) = (embedding_model IS NULL)",
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("ck_project_knowledge_embedding_matches_model"), "project_knowledge", type_="check"
    )
    op.drop_column("project_knowledge", "embedding")
    # Vectors are gone; mark every row for re-embedding.
    op.execute("UPDATE project_knowledge SET embedding_model = NULL, embedded_at = NULL")
    op.execute("DROP EXTENSION IF EXISTS vector")
