"""Records of background tasks: their state, progress, result and log."""

from datetime import datetime
from enum import StrEnum
from typing import Any, Final

from sqlalchemy import DateTime, Enum, ForeignKey, Index, String, Text, func, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, column_property, mapped_column

from tablesleuth.db.base import Base
from tablesleuth.db.tracked_table import TrackedTable


class TaskStatus(StrEnum):
    """The state of a background task. The last three are final."""

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


ACTIVE_STATUSES: Final = (TaskStatus.PENDING, TaskStatus.RUNNING)


class BackgroundTask(Base):
    """One run of a background task."""

    __tablename__ = "background_tasks"

    id: Mapped[int] = mapped_column(primary_key=True)
    celery_task_id: Mapped[str] = mapped_column(String(36), unique=True)
    task_type: Mapped[str] = mapped_column(String(50))
    # The table it works on, if any. Removing the table deletes the task, which also stops it.
    table_id: Mapped[int | None] = mapped_column(
        ForeignKey(TrackedTable.id, ondelete="CASCADE"), index=True
    )
    # What else it has to know, such as a snapshot.
    arguments: Mapped[dict[str, str]] = mapped_column(JSONB, default=dict, server_default="{}")
    status: Mapped[TaskStatus] = mapped_column(
        # Stored as text, so adding a status needs no migration.
        Enum(
            TaskStatus,
            native_enum=False,
            length=20,
            values_callable=lambda statuses: [status.value for status in statuses],
        )
    )
    progress_current: Mapped[int] = mapped_column(default=0)
    progress_total: Mapped[int] = mapped_column(default=0)
    progress_message: Mapped[str | None] = mapped_column(Text)
    result_summary: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    event_log: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, default=list, server_default="[]"
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The last sign of life from the worker that runs it.
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    table_name: Mapped[str | None] = column_property(
        select(TrackedTable.name).where(TrackedTable.id == table_id).scalar_subquery()
    )

    __table_args__ = (
        # A table has one active task of each type with the same arguments. Tasks without a
        # table are not limited.
        Index(
            "one_active_task_per_table",
            "table_id",
            "task_type",
            "arguments",
            unique=True,
            postgresql_where=status.in_(ACTIVE_STATUSES),
        ),
    )
