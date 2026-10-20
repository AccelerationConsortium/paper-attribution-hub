"""Model-override audit and post-publication status monitor.

Revision ID: 0027
Revises: 0026
Create Date: 2026-10-19
"""

from __future__ import annotations

from typing import Union

import sqlalchemy as sa
from alembic import op

revision: str = "0027"
down_revision: Union[str, None] = "0026"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "paper_classifications",
        sa.Column("model_override", sa.JSON(), nullable=True),
    )
    op.create_table(
        "paper_publication_status",
        sa.Column("paper_id", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("notices", sa.JSON(), nullable=False),
        sa.Column("sources_checked", sa.JSON(), nullable=False),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status_changed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("acknowledged_by", sa.String(), nullable=True),
        sa.ForeignKeyConstraint(["paper_id"], ["papers.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("paper_id"),
    )
    op.create_index(
        "ix_paper_publication_status_status",
        "paper_publication_status",
        ["status"],
    )
    op.create_index(
        "ix_paper_publication_status_checked_at",
        "paper_publication_status",
        ["checked_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_paper_publication_status_checked_at",
        table_name="paper_publication_status",
    )
    op.drop_index(
        "ix_paper_publication_status_status",
        table_name="paper_publication_status",
    )
    op.drop_table("paper_publication_status")
    op.drop_column("paper_classifications", "model_override")
