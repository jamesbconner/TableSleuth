"""The task that looks for files that nothing uses."""

from typing import Any

from tablesleuth.workers.celery_app import celery_app
from tablesleuth.workers.harness import TaskFailedError, TaskRun, run_task


async def _find_unused(run: TaskRun) -> dict[str, Any]:
    # Imported here, because delta-rs crashes in a worker when the parent process has loaded it.
    from tablesleuth.services import unused
    from tablesleuth.services.connections import ConnectionFailedError, NotFoundError

    try:
        return await unused.find_unused(run.sessions, run.task_id, run)
    except (ConnectionFailedError, NotFoundError, unused.NotCertainError) as exc:
        raise TaskFailedError(str(exc)) from exc


@celery_app.task(name="tablesleuth.find_unused_files")
def run_find_unused(task_id: int) -> None:
    """Find the unused files of the table that the task is about."""
    run_task(task_id, _find_unused)
