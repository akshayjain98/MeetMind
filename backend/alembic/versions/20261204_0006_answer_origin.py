"""answer origin: detected from the interview, or a lookup the user typed

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-04 22:59:42.983229

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | Sequence[str] | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "ai_answers",
        sa.Column(
            "origin",
            sa.Enum(
                "detected",
                "typed",
                name="answer_origin",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            server_default="detected",
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("ai_answers", "origin")
