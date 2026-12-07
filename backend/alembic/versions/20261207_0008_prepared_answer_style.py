"""answer style: record the style a prepared answer was written in; existing users keep points

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-07 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: str | Sequence[str] | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Null for existing rows: unknown style, so generated ones are rewritten in the user's style
    # (the prep worker picks them up at startup). Answers the user edited are left alone.
    op.add_column("prepared_answers", sa.Column("answer_style", sa.String(length=16)))
    # Users from before the read-aloud default (D62) had the bullet-point layout: keep it for
    # them unless they already chose. New users still default to read-aloud.
    op.execute(
        "UPDATE user_profiles"
        ' SET copilot_settings = copilot_settings || \'{"answer_style": "points"}\'::jsonb'
        " WHERE NOT copilot_settings ? 'answer_style'"
    )


def downgrade() -> None:
    op.drop_column("prepared_answers", "answer_style")
