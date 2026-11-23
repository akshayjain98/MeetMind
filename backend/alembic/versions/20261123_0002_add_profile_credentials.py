"""add profile credentials

The profile becomes the login principal for the single local account.
NOT NULL columns without defaults: fine pre-release (no existing rows); a populated table
would need a backfill step.

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-23 12:41:05.080887

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("user_profiles", sa.Column("username", sa.String(length=64), nullable=False))
    op.add_column(
        "user_profiles", sa.Column("password_hash", sa.String(length=255), nullable=False)
    )
    op.create_unique_constraint(op.f("uq_user_profiles_username"), "user_profiles", ["username"])
    op.create_check_constraint(
        op.f("ck_user_profiles_username_lowercase"), "user_profiles", "username = lower(username)"
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_user_profiles_username_lowercase"), "user_profiles", type_="check")
    op.drop_constraint(op.f("uq_user_profiles_username"), "user_profiles", type_="unique")
    op.drop_column("user_profiles", "password_hash")
    op.drop_column("user_profiles", "username")
