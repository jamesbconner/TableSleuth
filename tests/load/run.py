"""Tries a second copy of the application with very large tables, or stops parts of it on purpose.

Not a pytest test, because it needs Docker and takes minutes:

    uv run python make.py load-test
    uv run python make.py failure-test

The copy has its own ports, database and queue, and is removed afterwards. Yours isn't touched.
"""

import contextlib
import json
import os
import re
import secrets
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
PROJECT = "tablesleuth-load"
PORT = 3191
# New for every run, and handed to Docker without writing it to a file.
API_KEY = secrets.token_hex(16)
TABLES = ("iceberg_large", "delta_large")
# What a page may take, and the worker with two inspections at once.
PAGE_SECONDS = 1.0
INSPECTION_SECONDS = 180
WORKER_MB = 3000


class Copy:
    """The second copy of the application."""

    def __init__(self, folder: Path) -> None:
        """Prepare it, with a folder that will hold its tables."""
        self.tables = folder / "tables"
        self.tables.mkdir()
        empty = folder / "empty"
        empty.mkdir()
        settings = folder / "settings"
        # A file of its own, so that your .env is not used.
        settings.write_text(
            f"FRONTEND_PORT={PORT}\nAPI_PORT=8293\nPOSTGRES_PORT=5534\nREDIS_PORT=6481\n"
            f"LOCAL_TABLES_DIR={self.tables.as_posix()}\nAWS_CONFIG_DIR={empty.as_posix()}\n",
            encoding="utf-8",
        )
        self._compose = ("docker", "compose", "-p", PROJECT, "--env-file", str(settings))

    def compose(self, *arguments: str) -> str:
        """Run ``docker compose`` on this copy."""
        environment = {k: v for k, v in os.environ.items() if not k.startswith("AWS_")}
        environment |= {"TABLESLEUTH_PASSWORD": API_KEY, "TABLESLEUTH_API_KEY": API_KEY}
        done = subprocess.run(
            [*self._compose, *arguments],
            cwd=ROOT,
            env=environment,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        if done.returncode:
            raise RuntimeError(f"docker compose {arguments[0]} failed:\n{done.stderr[-3000:]}")
        return done.stdout

    def call(self, method: str, path: str, body: object = None) -> Any:
        """Call the API through nginx, as a browser does."""
        # By its number, because Windows tries localhost over IPv6 first, which takes two seconds.
        request = Request(
            f"http://127.0.0.1:{PORT}/api{path}",
            method=method,
            data=None if body is None else json.dumps(body).encode(),
            headers={"Content-Type": "application/json", "X-API-Key": API_KEY},
        )
        with urlopen(request, timeout=60) as response:
            text = response.read()
        return json.loads(text) if text else None

    def status_of(self, method: str, path: str) -> int:
        """Return only the status of an answer, or 0 without one."""
        try:
            self.call(method, path)
        except HTTPError as error:
            return error.code
        except URLError, OSError:
            return 0
        return 200

    def task(self, task_id: int) -> Any:
        """Return a task."""
        return self.call("GET", f"/tasks/{task_id}")

    def wait(self, task_id: int, seconds: float, until: Callable[[Any], bool] | None = None) -> Any:
        """Return a task once it has ended, or once something else is true of it."""
        until = until or (lambda task: task["status"] not in ("pending", "running"))
        end, task = time.monotonic() + seconds, None
        while time.monotonic() < end:
            # The API can be away for a moment while something else restarts.
            with contextlib.suppress(HTTPError, URLError, OSError):
                task = self.task(task_id)
                if until(task):
                    return task
            time.sleep(0.5)
        raise AssertionError(f"Still waiting after {seconds:.0f} seconds: {task}")

    def add(self, name: str) -> int:
        """Add a table to the library."""
        added = self.call("POST", "/tables", {"kind": "path", "path": f"/tables/{name}"})
        return int(added["id"])

    def inspect(self, table_id: int) -> int:
        """Start an inspection, or return the one that is running."""
        return int(self.call("POST", f"/tables/{table_id}/inspections")["id"])


def _backend_image() -> str:
    """Return the name that docker-compose.yml gives to the backend's image."""
    command = ("docker", "compose", "config", "--images", "api")
    # Compose asks for a password, also when there is no .env.
    environment = {**os.environ, "TABLESLEUTH_PASSWORD": API_KEY}
    names = subprocess.run(
        command, cwd=ROOT, env=environment, capture_output=True, text=True, check=True
    ).stdout.split()
    return next(name for name in names if "tablesleuth-backend" in name)


def build(folder: Path, commits: int, files: int) -> None:
    """Build the tables in the backend's image, in memory, because that is far quicker."""
    archive = folder.parent / "tables.tar"
    script = f"python /load/build.py /build {commits} {files} && tar cf - -C /build ."
    with archive.open("wb") as output:
        subprocess.run(
            [
                *("docker", "run", "--rm", "--user", "root", "--tmpfs", "/build:size=3g"),
                *("--volume", f"{ROOT / 'tests' / 'load'}:/load:ro"),
                *(_backend_image(), "sh", "-c", script),
            ],
            stdout=output,
            check=True,
        )
    with tarfile.open(archive) as tar:
        tar.extractall(folder, filter="data")
    archive.unlink()


@contextlib.contextmanager
def running_copy(commits: int, files: int) -> Iterator[Copy]:
    """Start a second copy with large tables, and remove it afterwards."""
    with tempfile.TemporaryDirectory(prefix="tablesleuth-load-") as name:
        copy = Copy(Path(name))
        try:
            print("Starting a second copy of the application", flush=True)
            copy.compose("up", "--build", "--detach", "--wait", "--wait-timeout", "180")
            print(f"Building tables with {commits * files:,} files", flush=True)
            build(copy.tables, commits, files)
            yield copy
        finally:
            copy.compose("down", "--volumes", "--timeout", "5")


@contextlib.contextmanager
def watched_memory(copy: Copy) -> Iterator[list[float]]:
    """Collect how much memory the worker uses, in MB."""
    worker, used, done = copy.compose("ps", "-q", "worker").strip(), [0.0], threading.Event()
    command = ["docker", "stats", "--no-stream", "--format", "{{.MemUsage}}", worker]

    def watch() -> None:
        while not done.is_set():
            text = subprocess.run(command, capture_output=True, text=True, check=False).stdout
            if match := re.match(r"([\d.]+)([MG])iB", text):
                used.append(float(match[1]) * (1024 if match[2] == "G" else 1))

    thread = threading.Thread(target=watch)
    thread.start()
    try:
        yield used
    finally:
        done.set()
        thread.join()


def _seconds(task: Any) -> float:
    from datetime import datetime

    start, end = (datetime.fromisoformat(task[name]) for name in ("created_at", "completed_at"))
    return (end - start).total_seconds()


def load(copy: Copy) -> list[str]:
    """Inspect both tables at once, look for unused files, and open every page."""
    problems = []

    def judge(name: str, value: float, limit: float, unit: str) -> None:
        good = value <= limit
        print(f"{'ok  ' if good else 'SLOW'} {name}: {value:.2f} {unit}", flush=True)
        if not good:
            problems.append(f"{name}: {value:.2f} {unit}, more than {limit}")

    ids = {name: copy.add(name) for name in TABLES}
    with watched_memory(copy) as used:
        for turn in ("first", "second"):
            started = {name: copy.inspect(table_id) for name, table_id in ids.items()}
            for name, task_id in started.items():
                task = copy.wait(task_id, 600)
                assert task["status"] == "completed", task
                assert task["result_summary"]["result"] == "complete", task
                judge(f"{turn} inspection of {name}", _seconds(task), INSPECTION_SECONDS, "s")
    judge("the worker's memory for both", max(used), WORKER_MB, "MB")
    with watched_memory(copy) as used:
        unused = copy.call("POST", f"/tables/{ids['iceberg_large']}/unused-files")["id"]
        task = copy.wait(unused, 900)
        print("    ", task["status"], task["progress_message"], flush=True)
        judge("looking for unused files", _seconds(task), 2 * INSPECTION_SECONDS, "s")
    judge("the worker's memory for that", max(used), WORKER_MB, "MB")
    for name, table_id in ids.items():
        path = f"/tables/{table_id}"
        newest, before = [
            each["snapshot_id"]
            for each in copy.call("GET", f"{path}/snapshots?limit=2")["snapshots"]
        ]
        listing = copy.call("POST", f"{path}/snapshots/{before}/files")
        copy.wait(listing["id"], 300)
        files = f"{path}/snapshots/{newest}/files"
        for page in (
            f"{path}/snapshots",
            f"{path}/trend",
            f"{path}/schema",
            f"{path}/findings",
            files,
            f"{files}?sort=bytes&descending=true",
            f"{files}?search=abc&offset=50",
            f"{path}/comparison?before={before}&after={newest}",
            "/dashboard",
            "/changes?limit=100",
            "/tasks",
        ):
            started_at = time.monotonic()
            copy.call("GET", page)
            shown = page.replace(path, name).replace(newest, "NEWEST").replace(before, "BEFORE")
            judge(shown, time.monotonic() - started_at, PAGE_SECONDS, "s")
    return problems


def _halfway(copy: Copy) -> tuple[int, int]:
    """Return a new table, and its inspection once it is busy reading versions."""
    table_id = copy.add("delta_large")
    task_id = copy.inspect(table_id)
    copy.wait(task_id, 60, lambda task: (task["progress_current"] or 0) > 3)
    return table_id, task_id


def _works_again(copy: Copy, table_id: int) -> str:
    task = copy.wait(copy.inspect(table_id), 300)
    assert task["status"] == "completed", task
    copy.call("DELETE", f"/tables/{table_id}")
    return str(task["status"])


def _ending(copy: Copy, task_id: int) -> str:
    task = copy.wait(task_id, 300)
    return f"{task['status']}: {task['progress_message']}"


def _worker_dies(copy: Copy) -> str:
    table_id, task_id = _halfway(copy)
    copy.compose("kill", "worker")
    copy.compose("start", "worker")
    ending = _ending(copy, task_id)
    _works_again(copy, table_id)
    return ending


def _redis_dies(copy: Copy) -> str:
    table_id, task_id = _halfway(copy)
    copy.compose("kill", "redis")
    refused = copy.status_of("POST", "/tasks/test")
    assert refused == 503, f"Starting a task without Redis answered {refused}"
    ending = _ending(copy, task_id)
    copy.compose("start", "redis")
    _works_again(copy, table_id)
    return ending


def _database_dies(copy: Copy) -> str:
    table_id, task_id = _halfway(copy)
    copy.compose("kill", "postgres")
    answered = copy.status_of("GET", "/tables")
    assert answered in (500, 503), f"A page without the database answered {answered}"
    time.sleep(5)
    copy.compose("start", "postgres")
    ending = _ending(copy, task_id)
    _works_again(copy, table_id)
    return ending


def _queue_is_lost(copy: Copy) -> str:
    copy.compose("stop", "worker")
    task_id = copy.call("POST", "/tasks/test")["id"]
    copy.compose("exec", "-T", "redis", "redis-cli", "FLUSHALL")
    copy.compose("start", "worker")
    return _ending(copy, task_id)


def failures(copy: Copy) -> list[str]:
    """Stop each part while a task needs it. The task must end, and the next one must work."""
    problems = []
    for name, attempt in {
        "the worker is killed": _worker_dies,
        "Redis is killed": _redis_dies,
        "PostgreSQL is killed": _database_dies,
        "the queue is lost before a task starts": _queue_is_lost,
    }.items():
        started = time.monotonic()
        try:
            print(f"ok   {name}: {attempt(copy)} ({time.monotonic() - started:.0f} s)", flush=True)
        except (AssertionError, RuntimeError, HTTPError, URLError, OSError) as error:
            problems.append(f"{name}: {error}")
            print(f"FAIL {problems[-1]}", flush=True)
        copy.compose("up", "--detach", "--wait")
    return problems


if __name__ == "__main__":
    attempts = {"load": (load, 1000, 100), "failures": (failures, 1000, 20)}
    run, commit_count, file_count = attempts[sys.argv[1]]
    with running_copy(commit_count, file_count) as second:
        found = run(second)
    sys.exit("\n".join(found) if found else 0)
