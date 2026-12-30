"""A task that only counts, to show that the queue, worker and live updates work."""

import asyncio
from typing import Any, Final

from tablesleuth.workers.celery_app import celery_app
from tablesleuth.workers.harness import TaskRun, run_task

STEPS: Final = 20
STEP_SECONDS: Final = 0.5


async def _count(run: TaskRun) -> dict[str, Any]:
    await run.log(f"Counting to {STEPS}")
    for step in range(1, STEPS + 1):
        await asyncio.sleep(STEP_SECONDS)
        await run.progress(step, STEPS, f"Step {step} of {STEPS}")
        if step % 5 == 0:
            await run.log(f"Reached step {step}")
    return {"steps": STEPS}


@celery_app.task(name="tablesleuth.test")
def run_test(task_id: int) -> None:
    """Count to 20 over ten seconds."""
    run_task(task_id, _count)
