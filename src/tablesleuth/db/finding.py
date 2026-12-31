"""Findings: what is wrong with a table, kept from one inspection to the next."""

from datetime import datetime
from typing import Any, Literal

from sqlalchemy import DateTime, ForeignKey, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from tablesleuth.db.base import Base
from tablesleuth.db.tracked_table import TrackedTable


class Finding(Base):
    """One problem of one table. The same problem is the same row in every inspection."""

    __tablename__ = "findings"

    id: Mapped[int] = mapped_column(primary_key=True)
    table_id: Mapped[int] = mapped_column(ForeignKey(TrackedTable.id, ondelete="CASCADE"))
    # A table that is created again starts with new findings.
    table_uuid: Mapped[str] = mapped_column(String(100))
    rule: Mapped[str] = mapped_column(String(50))
    # What it is about, such as a partition, if a rule can find several things.
    subject: Mapped[str] = mapped_column(Text)
    # Low, medium or high.
    level: Mapped[str] = mapped_column(String(10))
    # The words and numbers of the last time it was seen. See Problem in services/findings/facts.py.
    content: Mapped[dict[str, Any]] = mapped_column(JSONB)
    # Whether the last complete inspection still saw it.
    seen: Mapped[bool]
    # The level at which the user dismissed it. A worse one brings it back.
    dismissed_level: Mapped[str | None] = mapped_column(String(10))
    note: Mapped[str | None] = mapped_column(Text)
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (UniqueConstraint("table_id", "table_uuid", "rule", "subject"),)

    @property
    def state(self) -> Literal["open", "dismissed", "resolved"]:
        """Worked out from the rest, so that it can never contradict it."""
        if not self.seen:
            return "resolved"
        return "dismissed" if self.dismissed_level else "open"
