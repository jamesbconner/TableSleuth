"""Development commands for TableSleuth.

Run one with ``uv run python make.py <command>``, or without a command to see them all.
"""

import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import click

ROOT = Path(__file__).resolve().parent
FRONTEND = ROOT / "frontend"
API_TYPES = FRONTEND / "src" / "api" / "generated.ts"

PYTHON = (sys.executable, "-m")
# Not in package.json, because it needs an older TypeScript than the app.
TYPE_GENERATOR = ("npx", "--yes", "openapi-typescript@7.13.0")

# Name, command and folder. None depends on another, so `check` runs them side by side.
CHECKS: list[tuple[str, tuple[str, ...], Path]] = [
    ("lint", (*PYTHON, "ruff", "check", "."), ROOT),
    ("format", (*PYTHON, "ruff", "format", "--check", "."), ROOT),
    ("types", (*PYTHON, "mypy", "src", "make.py"), ROOT),
    ("security", (*PYTHON, "bandit", "-q", "-c", "pyproject.toml", "-r", "src"), ROOT),
    ("tests", (*PYTHON, "pytest", "-q"), ROOT),
    ("API types", (sys.executable, "make.py", "generate-types", "--check"), ROOT),
    ("frontend lint", ("npm", "run", "lint"), FRONTEND),
    ("frontend format", ("npm", "run", "format:check"), FRONTEND),
    ("frontend tests", ("npm", "test"), FRONTEND),
    ("frontend build", ("npm", "run", "build"), FRONTEND),
]


def _program(command: tuple[str, ...]) -> list[str]:
    """Find the program to start. On Windows, npm is a script that needs its full path."""
    found = shutil.which(command[0])
    if found is None:
        raise click.ClickException(f"{command[0]} is not installed")
    return [found, *command[1:]]


def _run(*command: str, folder: Path = ROOT) -> None:
    """Run a command, and stop with its exit code if it fails."""
    result = subprocess.run(_program(command), cwd=folder, check=False)
    if result.returncode:
        sys.exit(result.returncode)


def _run_check(command: tuple[str, ...], folder: Path) -> tuple[bool, str, float]:
    started = time.monotonic()
    result = subprocess.run(
        _program(command),
        cwd=folder,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        encoding="utf-8",
        errors="replace",
        env={**os.environ, "PYTHONUTF8": "1"},
        check=False,
    )
    return result.returncode == 0, result.stdout, time.monotonic() - started


@click.group()
def cli() -> None:
    """Development commands for TableSleuth."""


@cli.command()
def check() -> None:
    """Run every check that CI runs, except the ones that need Docker."""
    if "TEST_DATABASE_URL" not in os.environ:
        click.echo("TEST_DATABASE_URL is not set, so the tests in tests/db are skipped.")
    failed = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        running = {
            pool.submit(_run_check, command, folder): name for name, command, folder in CHECKS
        }
        for done in as_completed(running):
            name = running[done]
            passed, output, seconds = done.result()
            click.secho(
                f"{'passed' if passed else 'FAILED'}  {name} ({seconds:.0f} s)",
                fg="green" if passed else "red",
            )
            if not passed:
                failed.append(name)
                click.echo(output)
    if failed:
        raise click.ClickException(f"failed: {', '.join(failed)}")


@cli.command()
def fix() -> None:
    """Format the code, and fix what the linters can fix by themselves."""
    _run(*PYTHON, "ruff", "check", "--fix", "--exit-zero", ".")
    _run(*PYTHON, "ruff", "format", ".")
    _run("npm", "run", "format", folder=FRONTEND)


@cli.command(context_settings={"ignore_unknown_options": True})
@click.argument("arguments", nargs=-1, type=click.UNPROCESSED)
def test(arguments: tuple[str, ...]) -> None:
    """Run the Python tests. Accepts pytest's own options."""
    _run(*PYTHON, "pytest", *arguments)


@cli.command("generate-types")
@click.option("--check", "only_check", is_flag=True, help="Only report whether they are current.")
def generate_types(only_check: bool) -> None:
    """Write the frontend's TypeScript types for the API."""
    from tablesleuth.main import app

    with tempfile.TemporaryDirectory() as folder:
        schema, types = Path(folder, "openapi.json"), Path(folder, "generated.ts")
        schema.write_text(json.dumps(app.openapi()), encoding="utf-8")
        _run(*TYPE_GENERATOR, str(schema), "--output", str(types), folder=FRONTEND)
        generated = types.read_text(encoding="utf-8")
    if not only_check:
        API_TYPES.write_text(generated, encoding="utf-8", newline="\n")
    elif not API_TYPES.exists() or API_TYPES.read_text(encoding="utf-8") != generated:
        raise click.ClickException(
            "The API has changed. Run `uv run python make.py generate-types` and commit the result."
        )


@cli.command()
def up() -> None:
    """Build and start the whole application, or restart what changed."""
    _run("docker", "compose", "up", "--build", "--detach", "--wait")
    click.echo("Open http://localhost:3101")


@cli.command()
def down() -> None:
    """Stop the application. Its data is kept."""
    _run("docker", "compose", "down")


@cli.command("test-db")
def test_db() -> None:
    """Create the database for the tests in tests/db, inside the running application."""
    _run(
        *("docker", "compose", "exec", "postgres"),
        *("createdb", "-U", "tablesleuth", "tablesleuth_test"),
    )


@cli.command("load-test")
def load_test() -> None:
    """Try a second copy of the application with 100,000 files in a table. Takes minutes."""
    _run(sys.executable, "tests/load/run.py", "load")


@cli.command("failure-test")
def failure_test() -> None:
    """Stop parts of a second copy of the application while tasks run. Takes minutes."""
    _run(sys.executable, "tests/load/run.py", "failures")


@cli.command()
@click.argument("message")
def migration(message: str) -> None:
    """Write a migration for changed database tables. Read it before committing."""
    _run(*PYTHON, "alembic", "revision", "--autogenerate", "-m", message)


if __name__ == "__main__":
    # A Windows pipe can't show every symbol that the tools print.
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(errors="replace")
    cli()
