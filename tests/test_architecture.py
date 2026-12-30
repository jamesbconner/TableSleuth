"""Keeps the parts of the application apart. Complexity is checked by ruff (C901)."""

import ast
import importlib
from pathlib import Path

from tablesleuth.workers import harness
from tablesleuth.workers.celery_app import celery_app

PACKAGE = Path(__file__).resolve().parent.parent / "src" / "tablesleuth"

# What each part may import from the others. Every part must be listed.
ALLOWED: dict[str, set[str]] = {
    "main": {"api", "config", "db", "services"},
    "api": {"config", "db", "schemas", "services"},
    "workers": {"config", "db", "schemas", "services"},
    "services": {"config", "db", "exceptions", "models", "schemas", "utils"},
    "db": {"config"},
    "models": set(),
    "schemas": {"db"},
    "utils": set(),
    "config": set(),
    "exceptions": set(),
}

# Services put tasks on the queue, for which they need the Celery application, but no task code.
EXCEPTIONS = {
    ("services/health.py", "tablesleuth.workers.celery_app"),
    ("services/tasks.py", "tablesleuth.workers.celery_app"),
}


def _imports(path: Path) -> set[str]:
    """Return every module and name a file imports, including inside functions."""
    found = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            package = path.relative_to(PACKAGE.parent).parts[: -node.level] if node.level else ()
            module = ".".join([*package, *([node.module] if node.module else [])])
            # `from tablesleuth import services` names the part in the alias.
            names = [alias.name for alias in node.names] if module == "tablesleuth" else [""]
            found.update(f"{module}.{name}".rstrip(".") for name in names)
    return found


def _files() -> dict[str, Path]:
    files = {path.relative_to(PACKAGE).as_posix(): path for path in PACKAGE.rglob("*.py")}
    del files["__init__.py"]
    return files


def _part(name: str) -> str:
    return name.removesuffix(".py").split("/")[0]


def test_every_part_has_rules():
    assert {_part(name) for name in _files()} == set(ALLOWED)


def test_parts_only_import_what_they_may():
    found = set()
    for name, path in _files().items():
        for module in _imports(path):
            root, _, rest = module.partition(".")
            target = rest.split(".")[0]
            allowed = ALLOWED[_part(name)] | {_part(name)}
            if root == "tablesleuth" and target in ALLOWED and target not in allowed:
                found.add((name, module))
    # Equal, so that an exception that is no longer needed fails too.
    assert found == EXCEPTIONS


def test_only_the_api_knows_about_http():
    web = {"fastapi", "starlette"}
    users = {
        _part(name)
        for name, path in _files().items()
        if web & {module.split(".")[0] for module in _imports(path)}
    }
    assert users == {"main", "api"}


def test_the_worker_loads_every_task():
    with_tasks = {
        f"tablesleuth.workers.{path.stem}"
        for path in (PACKAGE / "workers").glob("*.py")
        if "@celery_app.task" in path.read_text(encoding="utf-8")
    }
    assert with_tasks == set(celery_app.conf.include)
    for module in with_tasks:
        importlib.import_module(module)
    assert "tablesleuth.test" in celery_app.tasks


def test_redis_does_not_hand_out_a_task_that_may_still_be_running():
    visibility_timeout = celery_app.conf.broker_transport_options["visibility_timeout"]
    assert visibility_timeout > harness.TIME_LIMIT_SECONDS
