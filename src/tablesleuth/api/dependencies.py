"""Values that FastAPI passes to the routes."""

from collections.abc import AsyncGenerator
from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from tablesleuth.db.session import session_factory


async def get_session() -> AsyncGenerator[AsyncSession]:
    """Open a database session for one request."""
    async with session_factory() as session:
        yield session


Session = Annotated[AsyncSession, Depends(get_session)]
