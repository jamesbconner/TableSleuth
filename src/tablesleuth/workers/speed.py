"""The task that tests how fast two versions of a table are."""

from typing import Any

from tablesleuth.workers.celery_app import celery_app
from tablesleuth.workers.harness import TaskFailedError, TaskRun, run_task


async def _speed_test(run: TaskRun) -> dict[str, Any]:
    # Imported here, because delta-rs crashes in a worker when the parent process has loaded it.
    from tablesleuth.services import speed
    from tablesleuth.services.connections import ConnectionFailedError, NotFoundError
    from tablesleuth.services.console import TurnedOffError

    try:
        return await speed.run_test(run.sessions, run.task_id, run)
    except (ConnectionFailedError, NotFoundError, TurnedOffError) as exc:
        raise TaskFailedError(str(exc)) from exc


@celery_app.task(name="tablesleuth.speed_test")
def run_speed_test(task_id: int) -> None:
    """Run the speed test that the task describes."""
    run_task(task_id, _speed_test)
