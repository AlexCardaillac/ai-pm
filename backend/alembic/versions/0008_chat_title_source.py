"""chat thread title source

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-17 10:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0008"
down_revision: str | Sequence[str] | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Existing titles are the trimmed first message (or "New chat"): "auto", so each existing
    # chat gets a generated title after its next successful run.
    op.add_column(
        "chat_threads",
        sa.Column("title_source", sa.String(length=20), server_default="auto", nullable=False),
    )
    op.create_check_constraint(
        op.f("ck_chat_threads_title_source"),
        "chat_threads",
        "title_source IN ('auto', 'generated', 'owner')",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_chat_threads_title_source"), "chat_threads", type_="check")
    op.drop_column("chat_threads", "title_source")
