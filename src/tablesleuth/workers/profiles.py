"""The tasks that profile columns."""

from typing import Any, Literal

from tablesleuth.workers.celery_app import celery_app
from tablesleuth.workers.harness import TaskFailedError, TaskRun, run_task


async def _work(run: TaskRun, what: Literal["table", "file"]) -> dict[str, Any]:
    # Imported here, because delta-rs crashes in a worker when the parent process has loaded it.
    from tablesleuth.services import profiles
    from tablesleuth.services.connections import ConnectionFailedError, NotFoundError

    work = {"table": profiles.profile_table, "file": profiles.profile_file}[what]
    try:
        return await work(run.sessions, run.task_id, run)
    except (ConnectionFailedError, NotFoundError) as exc:
        raise TaskFailedError(str(exc)) from exc


async def _profile(run: TaskRun) -> dict[str, Any]:
    return await _work(run, "table")


async def _profile_file(run: TaskRun) -> dict[str, Any]:
    return await _work(run, "file")


@celery_app.task(name="tablesleuth.profile")
def run_profile(task_id: int) -> None:
    """Profile columns of the snapshot that the task is about."""
    run_task(task_id, _profile)


@celery_app.task(name="tablesleuth.profile_file")
def run_profile_file(task_id: int) -> None:
    """Profile columns of the Parquet file that the task is about."""
    run_task(task_id, _profile_file)
