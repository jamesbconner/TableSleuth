"""Runs a test task the way the browser does, through nginx, and follows its live updates.

Not a pytest test, because it needs the whole application:

    docker compose exec -T api python - < tests/smoke/run_task.py
"""

import asyncio
import json
from urllib.request import Request, urlopen

from websockets.asyncio.client import connect

# The app is reached at "frontend" inside Docker, but only accepts the names a browser would use.
ADDRESS = "frontend"


def call(method: str, path: str) -> dict:
    """Call the API and return its answer."""
    url = f"http://{ADDRESS}/api/tasks{path}"
    request = Request(url, method=method, headers={"Host": "localhost"})
    with urlopen(request, timeout=10) as response:
        return json.load(response)


async def main() -> None:
    """Start a task, and check that updates arrive while it runs and that it completes."""
    seen = []
    updates = connect("ws://localhost/api/ws/tasks", host=ADDRESS, port=80)
    async with asyncio.timeout(60), updates as websocket:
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
