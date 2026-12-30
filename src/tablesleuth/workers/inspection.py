"""The tasks that inspect a table."""

from typing import Any

from tablesleuth.workers.celery_app import celery_app
from tablesleuth.workers.harness import TaskFailedError, TaskRun, run_task


async def _work(run: TaskRun, older: bool) -> dict[str, Any]:
    # Imported here, because delta-rs crashes in a worker when the parent process has loaded it.
    from tablesleuth.services.connections import ConnectionFailedError, NotFoundError
    from tablesleuth.services.inspection import inspect, read_older

    try:
        return await (read_older if older else inspect)(run.sessions, run.task_id, run)
    except (ConnectionFailedError, NotFoundError) as exc:
        raise TaskFailedError(str(exc)) from exc


async def _inspect(run: TaskRun) -> dict[str, Any]:
    return await _work(run, older=False)


async def _read_older(run: TaskRun) -> dict[str, Any]:
    return await _work(run, older=True)


@celery_app.task(name="tablesleuth.inspect")
def run_inspect(task_id: int) -> None:
    """Inspect the table that the task is about."""
    run_task(task_id, _inspect)


@celery_app.task(name="tablesleuth.read_older_versions")
def run_read_older(task_id: int) -> None:
    """Read the totals of older versions of the Delta table that the task is about."""
    run_task(task_id, _read_older)
