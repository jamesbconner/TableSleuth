"""Queries from the SQL console."""

from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from tablesleuth.db.base import Base


class ConsoleQuery(Base):
    """The text of a query. Its rows are never stored here."""

    __tablename__ = "console_queries"

    id: Mapped[int] = mapped_column(primary_key=True)
    sql: Mapped[str] = mapped_column(Text)
    # See ConsoleTable in schemas/console.py. A table can have been removed since.
    tables: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
