"""Celery application for background tasks."""

from celery import Celery

from tablesleuth.config import settings

celery_app = Celery("tablesleuth", broker=settings.redis_url)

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
    broker_connection_retry_on_startup=True,
)
