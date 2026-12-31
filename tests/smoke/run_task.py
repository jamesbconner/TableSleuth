"""Runs a test task the way the browser does, through nginx, and follows its live updates.

Not a pytest test, because it needs the whole application:

    docker compose exec -T api python - < tests/smoke/run_task.py
"""

import asyncio
import json
import os
from urllib.request import Request, urlopen

from websockets.asyncio.client import connect

# The app is reached at "frontend" inside Docker, but only accepts the names a browser would use.
ADDRESS = "frontend"


def sign_in() -> str:
    """Sign in with this container's password, and return the cookie."""
    body = json.dumps({"password": os.environ["TABLESLEUTH_PASSWORD"]}).encode()
    headers = {"Host": "localhost", "Content-Type": "application/json"}
    request = Request(f"http://{ADDRESS}/api/session", data=body, headers=headers)
    with urlopen(request, timeout=10) as response:
        return response.headers["Set-Cookie"].split(";")[0]


def call(method: str, path: str, cookie: str) -> dict:
    """Call the API and return its answer."""
    url = f"http://{ADDRESS}/api/tasks{path}"
    request = Request(url, method=method, headers={"Host": "localhost", "Cookie": cookie})
    with urlopen(request, timeout=10) as response:
        return json.load(response)


async def main() -> None:
    """Start a task, and check that updates arrive while it runs and that it completes."""
    seen = []
    cookie = await asyncio.to_thread(sign_in)
    updates = connect(
        "ws://localhost/api/ws/tasks",
        host=ADDRESS,
        port=80,
        additional_headers={"Cookie": cookie},
    )
    async with asyncio.timeout(60), updates as websocket:
        task_id = (await asyncio.to_thread(call, "POST", "/test", cookie))["id"]
        async for message in websocket:
            if json.loads(message)["task_id"] != task_id:
                continue
            task = await asyncio.to_thread(call, "GET", f"/{task_id}", cookie)
            seen.append(task["progress_current"])
            if task["status"] not in ("pending", "running"):
                break
    print(f"Task {task_id} {task['status']}, progress seen: {seen}")
    assert task["status"] == "completed", task
    assert len(set(seen)) > 5, "Too few live updates"


asyncio.run(main())
