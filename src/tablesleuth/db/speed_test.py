"""Speed tests: the same query on two versions of a table."""

from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from tablesleuth.db.base import Base
from tablesleuth.db.inspection import Snapshot
from tablesleuth.db.tracked_table import TrackedTable


class SpeedTest(Base):
    """A test that came to an end. It has no rows of the table, only values that the user wrote."""

    __tablename__ = "speed_tests"

    id: Mapped[int] = mapped_column(primary_key=True)
    table_id: Mapped[int] = mapped_column(
        ForeignKey(TrackedTable.id, ondelete="CASCADE"), index=True
    )
    before_row: Mapped[int] = mapped_column(ForeignKey(Snapshot.id, ondelete="CASCADE"))
    after_row: Mapped[int] = mapped_column(ForeignKey(Snapshot.id, ondelete="CASCADE"))
    # One of services/speed/kinds.py, with what it was used with: a column and maybe a condition, or
    # a query.
    kind: Mapped[str] = mapped_column(String(50))
    inputs: Mapped[dict[str, str]] = mapped_column(JSONB)
    # What was measured. See SpeedResults in schemas/speed.py.
    results: Mapped[dict[str, Any]] = mapped_column(JSONB)
    # Other versions of it can be faster or slower.
    engine: Mapped[str] = mapped_column(String(50))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    before: Mapped[Snapshot] = relationship(foreign_keys=before_row, lazy="joined")
    after: Mapped[Snapshot] = relationship(foreign_keys=after_row, lazy="joined")
