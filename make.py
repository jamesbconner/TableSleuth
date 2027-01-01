"""Development commands for TableSleuth.

Run one with ``uv run python make.py <command>``, or without a command to see them all.
"""

import io
import itertools
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

import click

ROOT = Path(__file__).resolve().parent
FRONTEND = ROOT / "frontend"
BACKUPS = ROOT / "backups"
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


def _in_postgres(script: str, **pipes: Any) -> int:
    """Run a script in the database's container, where the login is known. Returns its exit code."""
    command = _program(("docker", "compose", "exec", "-T", "postgres", "sh", "-c", script))
    return subprocess.run(command, cwd=ROOT, check=False, **pipes).returncode


def _new_file(folder: Path, name: str) -> Path:
    """Return a file that doesn't exist yet, because a backup must never replace another one."""
    names = itertools.chain([name], (f"{name}-{number}" for number in itertools.count(2)))
    return next(file for each in names if not (file := folder / f"{each}.dump").exists())


def _back_up() -> Path:
    """Write a copy of the database, and return its file once it is known to be whole."""
    BACKUPS.mkdir(exist_ok=True)
    file = _new_file(BACKUPS, f"tablesleuth-{datetime.now():%Y-%m-%d-%H%M%S}")
    unfinished = file.with_suffix(".unfinished")
    dump = 'pg_dump --format=custom --no-owner -U "$POSTGRES_USER" "$POSTGRES_DB"'
    with unfinished.open("wb") as output:
        failed = _in_postgres(dump, stdout=output)
    if failed or not _is_backup(unfinished):
        unfinished.unlink()
        raise click.ClickException("The database could not be copied. Is the application running?")
    unfinished.rename(file)
    return file


def _is_backup(file: Path) -> bool:
    with file.open("rb") as stream:
        return not _in_postgres("pg_restore --list", stdin=stream, stdout=subprocess.DEVNULL)


@contextmanager
def _dump_in(file: Path) -> Iterator[Path]:
    """Return a backup's copy of the database, which is inside a file from the Status page."""
    if not zipfile.is_zipfile(file):
        yield file
        return
    with tempfile.TemporaryDirectory() as folder:
        try:
            with zipfile.ZipFile(file) as archive:
                # Under a name of its own, whatever the file says.
                dump = Path(folder, "database.dump")
                with archive.open("database.dump") as source, dump.open("wb") as target:
                    shutil.copyfileobj(source, target)
        except KeyError, zipfile.BadZipFile:
            raise click.ClickException("This ZIP file has no backup in it, or is damaged") from None
        yield dump


@cli.command()
def backup() -> None:
    """Copy the running application's database to a file in backups/."""
    file = _back_up()
    click.echo(f"Saved {file.relative_to(ROOT)} ({file.stat().st_size / 1_000_000:.1f} MB)")
    click.echo("Your .env and config/ are not in it. Keep a copy of those yourself.")


@cli.command()
@click.argument("file", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--yes", is_flag=True, help="Don't ask.")
def restore(file: Path, yes: bool) -> None:
    """Replace the application's database by one from a backup, or from the Status page's download.

    Only use files that you made yourself. One from somebody else can run code in the database.

    Until the backup has been read and brought up to date, the current one stays as it is.
    """
    with _dump_in(file) as dump:
        _restore(dump, yes)
    if dump != file:
        click.echo("The settings in the file were not used. Copy what you need from them yourself.")


def _restore(file: Path, yes: bool) -> None:
    if not _is_backup(file):
        raise click.ClickException(
            "This is not a whole backup, or the application isn't running here"
        )
    if not yes:
        click.echo("Only go on with a file of your own: it can run code in the database.")
        click.confirm("Everything in the application is replaced. Go on?", abort=True)
    click.echo(f"The current database is saved as {_back_up().relative_to(ROOT)}")
    compose = ("docker", "compose")
    # They would write to the old one, and nobody can rename a database that is in use.
    _run(*compose, "stop", "api", "worker")
    try:
        _restore_into_new(file)
        if _in_postgres(_SWAP):
            raise click.ClickException("The databases could not be exchanged")
        # What it holds belongs to tasks of the old database.
        _run(*compose, "exec", "-T", "redis", "redis-cli", "FLUSHALL")
    finally:
        _run(*compose, "up", "--detach", "--wait")
    click.echo("Restored")


# PostgreSQL can't be connected to a database that it renames or drops, so this uses another one.
_ADMIN = 'psql --quiet -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d postgres'
_NEW = "${POSTGRES_DB}_restored"
_SWAP = f"""{_ADMIN} <<END
BEGIN;
ALTER DATABASE "$POSTGRES_DB" RENAME TO "${{POSTGRES_DB}}_replaced";
ALTER DATABASE "{_NEW}" RENAME TO "$POSTGRES_DB";
COMMIT;
DROP DATABASE "${{POSTGRES_DB}}_replaced";
END"""


def _restore_into_new(file: Path) -> None:
    """Read a backup into a database of its own, and bring that up to date."""
    # Without the backup as input, which only the last one may read.
    drop = f'{_ADMIN} </dev/null -c "DROP DATABASE IF EXISTS \\"{_NEW}\\""'
    create = f'{_ADMIN} </dev/null -c "CREATE DATABASE \\"{_NEW}\\""'
    read = f'pg_restore --exit-on-error --no-owner -U "$POSTGRES_USER" -d "{_NEW}"'
    with file.open("rb") as stream:
        failed = _in_postgres(f"{drop} && {create} && {read}", stdin=stream)
    # Fails for a backup from a newer version, whose changes this one doesn't know.
    upgrade = 'DATABASE_URL="${DATABASE_URL}_restored" alembic upgrade head'
    migrate = ("docker", "compose", "run", "--rm", "--no-deps", "migrate", "sh", "-c", upgrade)
    if failed or subprocess.run(_program(migrate), cwd=ROOT, check=False).returncode:
        _in_postgres(drop)
        raise click.ClickException(
            "The backup can't be used. It may be damaged, or from a newer version. The database "
            "was not changed"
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
