"""What inspections found: the history, schemas and file lists of tables in the library.

``table_uuid`` is the id a table has in its own metadata. It changes when a table is created again
under the same name, which starts a new history.
"""

from datetime import datetime
from typing import Any, Final

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    Index,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from tablesleuth.db.base import Base
from tablesleuth.db.task import BackgroundTask
from tablesleuth.db.tracked_table import TrackedTable


class Inspection(Base):
    """An inspection that came to an end. One that failed is only a failed task."""

    __tablename__ = "inspections"

    id: Mapped[int] = mapped_column(primary_key=True)
    table_id: Mapped[int] = mapped_column(
        ForeignKey(TrackedTable.id, ondelete="CASCADE"), index=True
    )
    task_id: Mapped[int | None] = mapped_column(ForeignKey(BackgroundTask.id, ondelete="SET NULL"))
    # Complete, partial or unreadable.
    result: Mapped[str] = mapped_column(String(20))
    # What could not be read, in words for the user.
    missing: Mapped[list[str]] = mapped_column(JSONB)
    # The rules that could not run, with the reason. None when no rule was tried.
    unchecked: Mapped[list[dict[str, str]] | None] = mapped_column(JSONB(none_as_null=True))
    # The table's current snapshot at that moment. Empty when nothing was ever written.
    snapshot_id: Mapped[str | None] = mapped_column(String(20))
    new_snapshots: Mapped[int]
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


# Digits of the largest number that the database holds.
_LONGEST_TOTAL: Final = 19


class Snapshot(Base):
    """One snapshot, or Delta version. It is kept after the table itself has dropped it."""

    __tablename__ = "snapshots"

    id: Mapped[int] = mapped_column(primary_key=True)
    table_id: Mapped[int] = mapped_column(ForeignKey(TrackedTable.id, ondelete="CASCADE"))
    table_uuid: Mapped[str] = mapped_column(String(100))
    # Text, because JavaScript can't hold Iceberg's 64-bit numbers.
    snapshot_id: Mapped[str] = mapped_column(String(20))
    parent_id: Mapped[str | None] = mapped_column(String(20))
    committed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    operation: Mapped[str | None] = mapped_column(Text)
    schema_id: Mapped[int | None]
    # Known, not_read or unavailable, see TotalsState in services/inspection/facts.py.
    totals: Mapped[str] = mapped_column(String(20), server_default="known")
    # Empty when the table's metadata doesn't say.
    data_files: Mapped[int | None] = mapped_column(BigInteger)
    delete_files: Mapped[int | None] = mapped_column(BigInteger)
    bytes: Mapped[int | None] = mapped_column(BigInteger)
    # Rows in the data files, and how many of those are left after row-level deletes.
    stored_rows: Mapped[int | None] = mapped_column(BigInteger)
    rows: Mapped[int | None] = mapped_column(BigInteger)
    # Everything the writer recorded about it.
    summary: Mapped[dict[str, Any]] = mapped_column(JSONB)
    # What the last inspection saw.
    in_table: Mapped[bool]
    is_current: Mapped[bool]

    __table_args__ = (
        UniqueConstraint("table_id", "table_uuid", "snapshot_id"),
        Index("snapshots_by_time", "table_id", "table_uuid", "committed_at"),
    )

    @property
    def deleted_rows(self) -> int | None:
        """Rows in the data files that are deleted, or None when that isn't known.

        When ``rows`` is empty, it is the most that it can be: two deletes can name the same row.
        """
        if self.stored_rows is None:
            return None
        if self.rows is not None:
            return self.stored_rows - self.rows
        # One equality delete can remove any number of rows.
        if self.summary.get("total-equality-deletes") != "0":
            return None
        positions = str(self.summary.get("total-position-deletes", ""))
        # A longer number can't be true, and Python refuses to read one that is far too long.
        if not positions.isdecimal() or len(positions) > _LONGEST_TOTAL:
            return None
        return min(int(positions), self.stored_rows)


class SchemaVersion(Base):
    """One schema that a table has or had, as its own metadata describes it."""

    __tablename__ = "schema_versions"

    id: Mapped[int] = mapped_column(primary_key=True)
    table_id: Mapped[int] = mapped_column(ForeignKey(TrackedTable.id, ondelete="CASCADE"))
    table_uuid: Mapped[str] = mapped_column(String(100))
    schema_id: Mapped[int]
    fields: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)

    __table_args__ = (UniqueConstraint("table_id", "table_uuid", "schema_id"),)


class FileList(Base):
    """The files of one snapshot."""

    __tablename__ = "file_lists"

    snapshot_row: Mapped[int] = mapped_column(
        ForeignKey(Snapshot.id, ondelete="CASCADE"), primary_key=True
    )
    # Deletion vectors can share a file or be in Delta's log, so the list can have more rows.
    files: Mapped[int]
    # Parquet, which is far smaller than one database row for each file.
    data: Mapped[bytes] = mapped_column(LargeBinary)
    # What a search for a value has to open, see services/inspection/column_searches.py.
    searches: Mapped[dict[str, Any]] = mapped_column(JSONB)
    # When it was stored, or last wanted for a comparison. The oldest are dropped first.
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
