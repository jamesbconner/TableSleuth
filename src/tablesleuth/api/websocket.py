"""Live updates for the browser."""

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator

from fastapi import APIRouter, WebSocket, WebSocketDisconnect, status

from tablesleuth.services import task_updates

logger = logging.getLogger(__name__)

router = APIRouter()


async def _forward(websocket: WebSocket, task_ids: AsyncIterator[int]) -> None:
    async for task_id in task_ids:
        await websocket.send_json({"task_id": task_id})


async def _until_disconnected(websocket: WebSocket) -> None:
    while True:
        await websocket.receive_text()


@router.websocket("/ws/tasks")
async def task_changes(websocket: WebSocket) -> None:
    """Send ``{"task_id": 12}`` whenever a task changes. The client then fetches the task."""
    try:
        async with task_updates.subscribe() as task_ids:
            # Accepted only now, so a client that is connected can't miss a change.
            await websocket.accept()
            async with asyncio.TaskGroup() as group:
                group.create_task(_forward(websocket, task_ids))
                group.create_task(_until_disconnected(websocket))
    except* WebSocketDisconnect:
        pass
    except* Exception as errors:
        # Usually Redis has gone. The client connects again by itself.
        logger.warning("Live updates stopped: %r", errors.exceptions)
        with contextlib.suppress(RuntimeError):
            await websocket.close(status.WS_1011_INTERNAL_ERROR)
