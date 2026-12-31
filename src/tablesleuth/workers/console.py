"""The task that runs a query from the SQL console."""

from typing import Any

from tablesleuth.workers.celery_app import celery_app
from tablesleuth.workers.harness import TaskFailedError, TaskRun, run_task


async def _run_query(run: TaskRun) -> dict[str, Any]:
    # Imported here, because delta-rs crashes in a worker when the parent process has loaded it.
    from tablesleuth.services import console
    from tablesleuth.services.connections import ConnectionFailedError, NotFoundError

    try:
        return await console.run_query(run.sessions, run.task_id, run)
    except (ConnectionFailedError, NotFoundError, console.TurnedOffError) as exc:
        raise TaskFailedError(str(exc)) from exc


@celery_app.task(name="tablesleuth.run_query")
def run_run_query(task_id: int) -> None:
    """Run the query that the task names."""
    run_task(task_id, _run_query)
