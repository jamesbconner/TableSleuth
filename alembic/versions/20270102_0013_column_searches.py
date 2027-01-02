"""column searches

Revision ID: 0013
Revises: 0012
Create Date: 2027-01-02 06:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0013"
down_revision: str | Sequence[str] | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

__all__ = ["branch_labels", "depends_on", "down_revision", "revision"]


def upgrade() -> None:
    """Drop the lists of files, which the next inspection reads again with what searches open."""
    op.execute("DELETE FROM file_lists")
    op.add_column(
        "file_lists",
        sa.Column("searches", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("file_lists", "searches")
