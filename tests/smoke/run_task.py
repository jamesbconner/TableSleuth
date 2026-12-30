"""Runs a test task the way the browser does, through nginx, and follows its live updates.

Not a pytest test, because it needs the whole application:

    docker compose exec -T api python - < tests/smoke/run_task.py
"""

import asyncio
import json
from urllib.request import Request, urlopen

from websockets.asyncio.client import connect

HOST = "frontend"


def call(method: str, path: str) -> dict:
    """Call the API and return its answer."""
    with urlopen(Request(f"http://{HOST}/api/tasks{path}", method=method), timeout=10) as response:
        return json.load(response)


async def main() -> None:
    """Start a task, and check that updates arrive while it runs and that it completes."""
    seen = []
    async with asyncio.timeout(60), connect(f"ws://{HOST}/api/ws/tasks") as websocket:
        task_id = (await asyncio.to_thread(call, "POST", "/test"))["id"]
        async for message in websocket:
            if json.loads(message)["task_id"] != task_id:
                continue
            task = await asyncio.to_thread(call, "GET", f"/{task_id}")
            seen.append(task["progress_current"])
            if task["status"] not in ("pending", "running"):
                break
    print(f"Task {task_id} {task['status']}, progress seen: {seen}")
    assert task["status"] == "completed", task
    assert len(set(seen)) > 5, "Too few live updates"


asyncio.run(main())
