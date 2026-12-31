"""The tasks that read a few rows."""

from typing import Any, Literal

from tablesleuth.workers.celery_app import celery_app
from tablesleuth.workers.harness import TaskFailedError, TaskRun, run_task


async def _work(run: TaskRun, what: Literal["table", "file"]) -> dict[str, Any]:
    # Imported here, because delta-rs crashes in a worker when the parent process has loaded it.
    from tablesleuth.services import samples
    from tablesleuth.services.connections import ConnectionFailedError, NotFoundError

    work = {"table": samples.read_table_rows, "file": samples.read_file_rows}[what]
    try:
        return await work(run.sessions, run.task_id, run)
    except (ConnectionFailedError, NotFoundError) as exc:
        raise TaskFailedError(str(exc)) from exc


async def _sample(run: TaskRun) -> dict[str, Any]:
    return await _work(run, "table")


async def _sample_file(run: TaskRun) -> dict[str, Any]:
    return await _work(run, "file")


@celery_app.task(name="tablesleuth.sample")
def run_sample(task_id: int) -> None:
    """Read a few rows of the snapshot that the task is about."""
    run_task(task_id, _sample)


@celery_app.task(name="tablesleuth.sample_file")
def run_sample_file(task_id: int) -> None:
    """Read the first rows of the Parquet file that the task is about."""
    run_task(task_id, _sample_file)
