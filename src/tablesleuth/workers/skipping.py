"""The task that checks what can be skipped in a Parquet file."""

from typing import Any

from tablesleuth.workers.celery_app import celery_app
from tablesleuth.workers.harness import TaskFailedError, TaskRun, run_task


async def _check_file(run: TaskRun) -> dict[str, Any]:
    # Imported here, because delta-rs crashes in a worker when the parent process has loaded it.
    from tablesleuth.services import skipping
    from tablesleuth.services.connections import ConnectionFailedError, NotFoundError

    try:
        return await skipping.check_file(run.sessions, run.task_id, run)
    except (ConnectionFailedError, NotFoundError) as exc:
        raise TaskFailedError(str(exc)) from exc


@celery_app.task(name="tablesleuth.check_file")
def run_check_file(task_id: int) -> None:
    """Check the Parquet file that the task is about."""
    run_task(task_id, _check_file)
