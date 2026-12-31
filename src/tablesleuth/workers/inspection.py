"""The tasks that read a table for the library."""

from typing import Any, Literal

from tablesleuth.workers.celery_app import celery_app
from tablesleuth.workers.harness import TaskFailedError, TaskRun, run_task


async def _work(
    run: TaskRun, step: Literal["inspect", "read_older", "list_files"]
) -> dict[str, Any]:
    # Imported here, because delta-rs crashes in a worker when the parent process has loaded it.
    from tablesleuth.services import inspection
    from tablesleuth.services.connections import ConnectionFailedError, NotFoundError

    work = {
        "inspect": inspection.inspect,
        "read_older": inspection.read_older,
        "list_files": inspection.list_files,
    }[step]
    try:
        return await work(run.sessions, run.task_id, run)
    except (ConnectionFailedError, NotFoundError) as exc:
        raise TaskFailedError(str(exc)) from exc


async def _inspect(run: TaskRun) -> dict[str, Any]:
    return await _work(run, "inspect")


async def _read_older(run: TaskRun) -> dict[str, Any]:
    return await _work(run, "read_older")


async def _list_files(run: TaskRun) -> dict[str, Any]:
    return await _work(run, "list_files")


@celery_app.task(name="tablesleuth.inspect")
def run_inspect(task_id: int) -> None:
    """Inspect the table that the task is about."""
    run_task(task_id, _inspect)


@celery_app.task(name="tablesleuth.read_older_versions")
def run_read_older(task_id: int) -> None:
    """Read the totals of older versions of the Delta table that the task is about."""
    run_task(task_id, _read_older)


@celery_app.task(name="tablesleuth.list_files")
def run_list_files(task_id: int) -> None:
    """List the files of the snapshot that the task is about."""
    run_task(task_id, _list_files)
