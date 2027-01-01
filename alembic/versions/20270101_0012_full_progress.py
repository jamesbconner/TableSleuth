"""full progress of completed tasks

Revision ID: 0012
Revises: 0011
Create Date: 2027-01-01 04:30:00+00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0012"
down_revision: str | Sequence[str] | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

__all__ = ["branch_labels", "depends_on", "down_revision", "revision"]


def upgrade() -> None:
    """Complete the progress of tasks that 1.0.0 left below the total."""
    op.execute(
        "UPDATE background_tasks SET progress_current = progress_total "
        "WHERE status = 'completed' AND progress_current < progress_total"
    )


def downgrade() -> None:
    """Leave it. Nothing depends on how far these tasks seemed to be."""
