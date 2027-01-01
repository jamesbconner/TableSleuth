# One image for the API and the Celery worker. docker-compose.yml sets the worker's command.

FROM python:3.14-slim AS builder
COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
# Dependencies first, so a source change doesn't reinstall them.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY README.md ./
COPY src ./src
RUN uv sync --locked --no-dev
# Built in, because a worker never downloads code while it runs.
RUN DUCKDB_EXTENSIONS_DIR=/app/duckdb .venv/bin/python -m tablesleuth.services.queries.duck

# Only for its pg_dump. That must be as old as the database in docker-compose.yml, or the program that
# restores a download there can't read it. Debian's own is newer.
FROM postgres:16-trixie AS postgres

FROM python:3.14-slim
LABEL org.opencontainers.image.source="https://github.com/jamesbconner/TableSleuth" \
    org.opencontainers.image.licenses="Apache-2.0" \
    org.opencontainers.image.description="TableSleuth, API and worker"
RUN apt-get update && apt-get install --yes --no-install-recommends libpq5 \
    && rm -rf /var/lib/apt/lists/*
COPY --from=postgres /usr/lib/postgresql/16/bin/pg_dump /usr/local/bin/
# Fails when it lacks a library.
RUN pg_dump --version
RUN useradd --create-home appuser
WORKDIR /app
COPY --from=builder /app/.venv ./.venv
COPY --from=builder /app/duckdb ./duckdb
COPY alembic.ini ./
COPY alembic ./alembic
COPY src ./src
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 DUCKDB_EXTENSIONS_DIR=/app/duckdb
USER appuser
EXPOSE 8193
CMD ["uvicorn", "tablesleuth.main:app", "--host", "0.0.0.0", "--port", "8193"]
