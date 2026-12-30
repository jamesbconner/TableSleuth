# TableSleuth

A web application that inspects Iceberg tables, Delta tables and Parquet files. Version 1.0 is being
built on `main`; 0.6, with the terminal interface, is on `release/0.6`.

Read before you start: `tasks/todo.md` (progress), `tasks/lessons.md` (past mistakes),
`docs/decisions/` (what was decided and why). For product and interface work, also `PRODUCT.md` and
`DESIGN.md`.

## Working rules

- **Plan first** for anything with three or more steps or a design decision. Put the plan in
  `tasks/todo.md` and check it with the user before building. If it goes wrong, stop and plan again.
- **Prove it works** before calling it done: run it, not only the tests. Report what was not checked.
- **Fix causes, not symptoms.** For a bug report or a failing check, find and fix it without asking
  for guidance.
- **Keep changes small and simple.** Touch only what is needed.
- **After a correction from the user,** add the lesson to `tasks/lessons.md`.
- **Subagents** suit research and exploration. Give each one narrow task. They don't commit, push or
  merge.

## Git and GitHub

- Never commit to `main`. Use a branch and a pull request.
- Merge only when the user approves that pull request, with a merge commit. Read every check's result
  first: `gh pr checks` succeeds even when a check failed or never ran.
- Conventional Commits: `feat(scope): Summary`.
- Never put real paths, bucket names, account ids, table names or personal details in commits, issues
  or pull requests.
- Never overwrite or delete `.env` or `.pyiceberg.yaml` without confirming the path and making a
  backup.

## Commands

Use `uv`, never `pip`. `uv run python make.py` lists every command.

| Command | Does |
|---|---|
| `uv run python make.py check` | Every check CI runs, except those that need Docker |
| `uv run python make.py fix` | Formats, and fixes lint errors |
| `uv run python make.py up` | Builds and starts the application at http://localhost:3101 |
| `uv run python make.py generate-types` | Updates the frontend's types after the API changes |
| `uv run python make.py migration "message"` | Writes a migration after `db/` changes |

The tests in `tests/db` are skipped unless `TEST_DATABASE_URL` is set. The README shows how.

## Architecture

```
browser → nginx → FastAPI (api/) → services/ → PostgreSQL, storage
                        ↓ Redis queue
                  Celery (workers/) → services/
```

- `tests/test_architecture.py` lists which part may import which. Only `api/` and `main.py` know about
  HTTP.
- **Anything slow is a background task.** A Celery task only calls `run_task` in `workers/harness.py`,
  which handles progress, cancelling, time limits and errors. Blocking calls go in a thread.
- **PostgreSQL holds the truth about tasks.** The WebSocket only says which task changed, and the page
  fetches it again.
- Pages and components get data through `frontend/src/hooks/`, never from the API client directly.
- The same images must run on a PC, AWS and Azure: settings come from environment variables, and
  containers share no folders.

## Rules for the analysis code

- **Rebuild, don't port.** 0.6 code is a reference. Check what the current libraries can do first, and
  delete the 0.6 code a feature replaces. See `docs/decisions/0002-rebuild-and-new-features.md`.
- **Never write to a table or catalog.**
- **Never guess.** Unsupported or unreadable data gets a clear message, not a partial number.
- Never use delta-rs in the Celery parent process, because it crashes after a fork. Import native
  libraries inside tasks.
- Check results against the test tables in `tests/fixtures/tables`, which come with Spark's answers.
- More rules from the experiments are in `docs/decisions/0001-m0-findings.md`.

## Code

- Python 3.14, 100 characters a line, mypy strict, Google-style docstrings on public code.
- Functions stay at a complexity of 10 or less (15 in the frontend). Don't add a `noqa` for it.
- Comments explain why, in plain words.
- Tests replace the network, not our own code. A test must fail when the thing it covers breaks.
