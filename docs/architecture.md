# Architecture

```mermaid
flowchart LR
    B[Browser] --> N[nginx<br>React app]
    N -->|"/api"| A[FastAPI]
    A --> P[(PostgreSQL)]
    A -->|starts tasks| R[(Redis)]
    R --> W[Celery worker]
    W --> P
    W -->|says what changed| R
    R -.->|WebSocket| B
    A --> T[Tables:<br>folders, S3, catalogs]
    W --> T
```

Everything runs in Docker Compose. The same images are meant to run on AWS and Azure later, so
settings only come from environment variables, and containers share no folders.

| Part | Does |
|---|---|
| nginx (`frontend/`) | Serves the React application, and passes `/api` on |
| FastAPI (`src/tablesleuth/api/`) | Answers from PostgreSQL. Reads tables only for small things, such as listing a catalog |
| Celery worker (`src/tablesleuth/workers/`) | Everything slow: inspections, samples, profiles, speed tests, SQL |
| Services (`src/tablesleuth/services/`) | All the logic. They know nothing about HTTP or Celery |
| PostgreSQL (`src/tablesleuth/db/`, `alembic/`) | The library, history, findings and tasks |
| Redis | The queue, announcements, and rows and profiles that are kept for a while |

`tests/test_architecture.py` lists which part may import which others, and fails when that is broken.

## An inspection

```mermaid
sequenceDiagram
    participant B as Browser
    participant A as API
    participant P as PostgreSQL
    participant R as Redis
    participant W as Worker
    B->>A: POST /api/tables/1/inspections
    A->>P: Record the task
    A->>R: Put it on the queue
    A-->>B: The task
    R->>W: The task's id
    W->>W: Read the table's metadata
    W->>P: Snapshots, schemas, file list, findings
    W->>R: "Task 12 changed"
    R-->>B: "Task 12 changed" (WebSocket)
    B->>A: GET /api/tasks/12
```

**PostgreSQL holds the truth about tasks.** The WebSocket only says which one changed, and the page
asks for it again. So a lost message is never a wrong state.

A worker gives a sign of life every 15 seconds. Tasks without one, and waiting tasks that Redis has
lost, are marked as failed. Celery tasks only call `run_task` in `workers/harness.py`, which handles
progress, cancelling, the time limit of an hour and errors.

## What is stored

| Table | Contents |
|---|---|
| `tracked_tables` | The library, with each table's source and report |
| `inspections`, `snapshots`, `schema_versions` | What inspections read. Kept after the table drops a snapshot |
| `file_lists` | The files of a version, compressed. The 10 newest of each table |
| `findings` | Open, dismissed and resolved ones |
| `speed_tests`, `console_queries` | What was run |
| `background_tasks` | Tasks with their progress, log and result |
| `app_settings` | Limits that were changed |

Files belong to a snapshot that never changes, so one that was read is not read again.

## Which library reads what

| Library | For |
|---|---|
| PyIceberg | Catalogs, and the metadata of Iceberg tables |
| delta-rs | Delta tables. Never in the parent process of the worker, because it crashes after a fork |
| PyArrow | Parquet footers, and access to files |
| DuckDB | Rows: samples, profiles, speed tests, SQL |

## Protection

- **Everything needs signing in,** except the page's own code and the health check. `api/access.py` checks
  that in front of all routes. It takes a signed cookie or the API key, and refuses HTTP from other
  computers. [The decision](decisions/0003-one-password.md) says why it works like this.
- **Nothing is written.** Tables are opened by a reader that refuses to write or delete
  (`services/storage/iceberg_io.py`), and local folders are mounted read-only.
- **Every location is checked** by `services/storage/paths.py`, also those inside of a table's metadata,
  because a table from somewhere else could name any file.
- **A table or a REST catalog can't choose the class that reads it,** which PyIceberg would allow.
- **DuckDB is locked** before it runs anything: only the table's place can be read, and settings can't be
  changed. SQL from people is also taken apart first, and only what is known to be harmless is allowed.
- **Errors never repeat what a library said.** That goes to the log.
- **Other websites can't use the API** through your browser, and unknown host names are refused.

## The API

http://localhost:3101/api/docs describes it once you have signed in, and `/api/openapi.json` is the same for programs. The
frontend's types are generated from it. Starting a task returns its record, and `GET /api/tasks/{id}`
says when it is done. Snapshot ids are text, because they are too large for numbers in JavaScript.

## Decisions

[docs/decisions](decisions/) has the design decisions with the evidence behind them.
