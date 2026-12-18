from __future__ import annotations

from celery import Celery
from celery.schedules import crontab

from app.config import settings

celery_app = Celery(
    "metacritic_ai",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=["app.tasks.crawler"],
)

celery_app.conf.update(
    timezone="UTC",
    enable_utc=True,
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    worker_prefetch_multiplier=1,
    task_acks_late=True,
    beat_schedule={
        "hourly-metacritic-crawl": {
            "task": "app.tasks.crawler.run_crawl_batch",
            "schedule": crontab(minute=0),
            "kwargs": {"trigger_type": "scheduled", "batch_size": settings.crawl_batch_size},
        }
    },
)
