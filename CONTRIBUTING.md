# Contributing

Bug reports, ideas and pull requests are welcome. For a larger change, open an issue first, so that
nobody does work that doesn't fit. Be kind to each other.

**Issues and pull requests are public.** Never put real paths, bucket names, account numbers, table
names or credentials in them.

## Setting up

You need Docker with Compose, [uv](https://docs.astral.sh/uv/), Node 26 and Git. uv installs the right
Python.

    git clone https://github.com/jamesbconner/TableSleuth.git
    cd TableSleuth
    uv sync --extra dev
    npm ci --prefix frontend
    uv run pre-commit install
    uv run python make.py check

To run the application, also follow the [quickstart](README.md#quickstart).

The third command also installs the uv version that this project uses. If yours is another one, activate
`.venv` to use it.

## Commands

`uv run python make.py` lists all of them.

| Command | Does |
|---|---|
| `check` | Every check that CI runs, except those that need Docker |
| `fix` | Formats, and fixes what the linters can |
| `up`, `down` | Starts and stops the application |
| `generate-types` | Updates the frontend's types after the API has changed |
| `migration "message"` | Writes a migration after `src/tablesleuth/db/` has changed. Read it before you commit it |
| `load-test` | Tables with 100,000 files, in a second copy of the application |
| `failure-test` | Stops the worker, Redis and PostgreSQL during tasks, in a second copy |

For the frontend, `npm run dev` in `frontend/` serves it at http://localhost:5174 and reloads it as files
change. It uses the API from Docker. After changing the backend, run `make.py up` again.

## Tests

    uv run pytest                    # Python
    npm test --prefix frontend       # Frontend

[tests/README.md](tests/README.md) says what is where. The tests in `tests/db` need PostgreSQL, and are
skipped without it. To run them against the one in Docker:

    uv run python make.py test-db
    export TEST_DATABASE_URL=postgresql+asyncpg://tablesleuth:tablesleuth_dev_password@127.0.0.1:5434/tablesleuth_test
    uv run pytest tests/db

In PowerShell, the second line is `$env:TEST_DATABASE_URL = "postgresql+asyncpg://…"`.

- A test must fail when the thing that it covers breaks.
- Tests replace the network, not our own code.
- Results are compared with the [test tables](tests/fixtures/tables/README.md), which come with the
  answers that Spark gave.
- Every frontend test also checks the accessibility of what it leaves on the screen.

## Code

[Architecture](docs/architecture.md) explains the parts. The checks enforce most rules: Ruff, mypy
strict, Bandit, ESLint and Prettier.

- Python has 100 characters a line, types everywhere, and Google-style docstrings on public code.
- Functions have a complexity of 10 or less, and 15 in the frontend. Split them instead of adding an
  exception.
- Comments say why, in plain words.
- **Never write to a table or catalog.**
- **Never guess.** What can't be read gets a clear message, not a number that may be wrong.
- Anything slow is a background task.
- Interface texts and looks follow [DESIGN.md](DESIGN.md).

## Pull requests

1. Create a branch from `main`.
2. Use [Conventional Commits](https://www.conventionalcommits.org/), such as
   `fix(parquet): Read files without statistics`.
3. Say what changed, how you tried it, and what you did not check.
4. Update the documentation, and `CHANGELOG.md` if users notice the change.

All checks must pass. The maintainer merges.

## Releases

Version numbers follow [Semantic Versioning](https://semver.org/). Not every version is released. For a new
version, the maintainer:

1. sets it in `pyproject.toml` and `src/tablesleuth/__init__.py`, and runs `uv lock`;
2. gives the changes in `CHANGELOG.md` a heading with the version.

To release it as well, the maintainer:

1. sets it in `docker-compose.yml`, `README.md` and `docs/setup.md`, which say what people install. They
   keep the last released version until then, because nothing else can be downloaded;
2. merges that, and pushes a tag such as `v1.0.0`. The part of `CHANGELOG.md` under that version becomes the
   release notes, so it should also have what came with versions that were not released.

GitHub then builds the images for Intel and ARM, tries them, publishes them, and follows the quickstart
with them. Only when that worked, it makes them `latest` and creates the release. `.github/workflows/release.yml` has the steps.
