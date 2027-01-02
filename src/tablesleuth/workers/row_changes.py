"""The task that finds the rows that changed between two versions."""

from typing import Any

from tablesleuth.workers.celery_app import celery_app
from tablesleuth.workers.harness import TaskFailedError, TaskRun, run_task


async def _compare_rows(run: TaskRun) -> dict[str, Any]:
    # Imported here, because delta-rs crashes in a worker when the parent process has loaded it.
    from tablesleuth.services import row_changes
    from tablesleuth.services.connections import ConnectionFailedError, NotFoundError

    try:
        return await row_changes.compare_rows(run.sessions, run.task_id, run)
    except (ConnectionFailedError, NotFoundError) as exc:
        raise TaskFailedError(str(exc)) from exc


@celery_app.task(name="tablesleuth.compare_rows")
def run_compare_rows(task_id: int) -> None:
    """Compare the rows of the two versions that the task names."""
    run_task(task_id, _compare_rows)
