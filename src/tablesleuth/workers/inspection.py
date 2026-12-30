"""The task that inspects a table."""

from typing import Any

from tablesleuth.workers.celery_app import celery_app
from tablesleuth.workers.harness import TaskFailedError, TaskRun, run_task


async def _inspect(run: TaskRun) -> dict[str, Any]:
    # Imported here, because delta-rs crashes in a worker when the parent process has loaded it.
    from tablesleuth.services.connections import ConnectionFailedError, NotFoundError
    from tablesleuth.services.inspection import inspect

    try:
        return await inspect(run.sessions, run.task_id, run)
    except (ConnectionFailedError, NotFoundError) as exc:
        raise TaskFailedError(str(exc)) from exc


@celery_app.task(name="tablesleuth.inspect")
def run_inspect(task_id: int) -> None:
    """Inspect the table that the task is about."""
    run_task(task_id, _inspect)
