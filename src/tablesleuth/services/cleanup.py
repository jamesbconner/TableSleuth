"""Removes the records of old tasks.

Nothing else needs it. The history of tables is meant to stay, a table keeps its ten newest file
lists, and the results that Redis holds expire by themselves.
"""

import asyncio
import logging
from datetime import timedelta
from typing import Final

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tablesleuth.config import settings
from tablesleuth.db import ACTIVE_STATUSES, BackgroundTask, TaskStatus

logger = logging.getLogger(__name__)

EVERY_SECONDS: Final = 6 * 3600.0


async def remove_old_tasks(session: AsyncSession, days: int) -> int:
    """Remove tasks that ended more than some days ago.

    The newest completed task of each kind stays for every table, because pages can still show its
    result, such as the unused files that were found last.

    Returns:
        How many were removed.
    """
    newest = (
        select(func.max(BackgroundTask.id))
        .where(BackgroundTask.table_id.is_not(None), BackgroundTask.status == TaskStatus.COMPLETED)
        .group_by(BackgroundTask.table_id, BackgroundTask.task_type)
    )
    removed = await session.scalars(
        delete(BackgroundTask)
        .where(
            BackgroundTask.status.not_in(ACTIVE_STATUSES),
            BackgroundTask.completed_at < func.now() - timedelta(days=days),
            BackgroundTask.id.not_in(newest),
        )
        .returning(BackgroundTask.id)
        .execution_options(synchronize_session=False)
    )
    count = len(removed.all())
    await session.commit()
    return count


async def keep_clean(sessions: async_sessionmaker[AsyncSession]) -> None:
    """Remove old tasks now and then, until cancelled."""
    days = settings.tasks_kept_days
    if days == 0:
        return
    while True:
        try:
            async with sessions() as session:
                if count := await remove_old_tasks(session, days):
                    logger.info("Removed %d tasks that ended over %d days ago", count, days)
        except Exception as exc:
            logger.warning("Could not remove old tasks: %s", type(exc).__name__)
        await asyncio.sleep(EVERY_SECONDS)
