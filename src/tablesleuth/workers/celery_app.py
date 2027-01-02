"""Celery application for background tasks."""

from celery import Celery

from tablesleuth.config import settings

celery_app = Celery(
    "tablesleuth",
    broker=settings.redis_url,
    include=[
        "tablesleuth.workers.console",
        "tablesleuth.workers.diagnostics",
        "tablesleuth.workers.inspection",
        "tablesleuth.workers.profiles",
        "tablesleuth.workers.row_changes",
        "tablesleuth.workers.samples",
        "tablesleuth.workers.skipping",
        "tablesleuth.workers.speed",
        "tablesleuth.workers.unused",
    ],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    task_default_queue="tablesleuth",
    # Task state is kept in PostgreSQL, so Celery stores no results.
    task_ignore_result=True,
    # A task lost with its worker goes back on the queue.
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    # When stopped, a worker gives its tasks this long, then puts them back on the queue. This
    # depends on REMAP_SIGTERM and stop_grace_period in docker-compose.yml.
    worker_soft_shutdown_timeout=5.0,
    # Redis hands a task to another worker when this much time passes without it finishing. It
    # must be longer than the harness's time limit, or a slow task would run twice.
    broker_transport_options={"visibility_timeout": 2 * 3600},
    broker_connection_retry_on_startup=True,
)
