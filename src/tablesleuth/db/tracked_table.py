"""The library: tables that the user added, with what the last check said."""

from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from tablesleuth.db.base import Base


class TrackedTable(Base):
    """One table in the library. The table itself is never changed."""

    __tablename__ = "tracked_tables"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    source: Mapped[dict[str, Any]] = mapped_column(JSONB)
    # A hash of the source, because sources can be too long for a unique index.
    source_key: Mapped[str] = mapped_column(String(64), unique=True)
    # From the last check that could open the table.
    report: Mapped[dict[str, Any]] = mapped_column(JSONB)
    reported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # What the last inspection found besides snapshots, schemas and files: see Details in
    # services/inspection/facts.py. Empty before the first one.
    details: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    # Why the latest check could not open it. Empty again after one that could.
    check_error: Mapped[str | None] = mapped_column(Text)
    # When a check last found another table under the same name.
    recreated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
