"""record end-to-end answer latency (interviewer stops speaking -> first token)

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-04 10:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | Sequence[str] | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("ai_answers", sa.Column("speech_to_first_token_ms", sa.Integer(), nullable=True))
    op.create_check_constraint(
        op.f("ck_ai_answers_speech_to_first_token_ms_nn"),
        "ai_answers",
        "speech_to_first_token_ms IS NULL OR speech_to_first_token_ms >= 0",
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("ck_ai_answers_speech_to_first_token_ms_nn"), "ai_answers", type_="check"
    )
    op.drop_column("ai_answers", "speech_to_first_token_ms")
