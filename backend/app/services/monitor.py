from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any

import redis

from app.config import settings

logger = logging.getLogger(__name__)

WORKERS_HASH_KEY = "monitor:workers"
EVENTS_LIST_KEY = "monitor:events"
PUBSUB_CHANNEL = "monitor:stream"
CRAWL_LOCK_KEY = "crawl:active_lock"
MAX_EVENTS = 100


class LiveMonitor:
    """Publishes real-time worker state & events to Redis for SSE live monitoring."""

    def __init__(self, redis_url: str | None = None) -> None:
        self._redis = redis.Redis.from_url(redis_url or settings.redis_url, decode_responses=True)

    @staticmethod
    def _now_iso() -> str:
        return datetime.now(timezone.utc).isoformat()

    def set_worker_state(
        self,
        worker_id: str,
        *,
        status: str,
        run_id: int | None = None,
        current_game: str | None = None,
        stage: str | None = None,
        progress_current: int = 0,
        progress_total: int = 0,
    ) -> None:
        payload = {
            "worker_id": worker_id,
            "status": status,
            "run_id": run_id,
            "current_game": current_game,
            "stage": stage,
            "progress_current": progress_current,
            "progress_total": progress_total,
            "updated_at": self._now_iso(),
        }
        try:
            self._redis.hset(WORKERS_HASH_KEY, worker_id, json.dumps(payload, ensure_ascii=False))
            if status == "running":
                self._redis.expire(CRAWL_LOCK_KEY, 180)
            self._redis.publish(
                PUBSUB_CHANNEL,
                json.dumps({"type": "worker_state", "data": payload}, ensure_ascii=False),
            )
        except Exception as exc:
            logger.debug("Monitor set_worker_state error: %s", exc)

    def emit_event(
        self,
        message: str,
        *,
        level: str = "info",
        worker_id: str = "worker",
        run_id: int | None = None,
        game_slug: str | None = None,
        stage: str | None = None,
    ) -> None:
        event = {
            "ts": self._now_iso(),
            "level": level,
            "worker_id": worker_id,
            "run_id": run_id,
            "game_slug": game_slug,
            "stage": stage,
            "message": message,
        }
        encoded = json.dumps(event, ensure_ascii=False)
        try:
            pipe = self._redis.pipeline()
            pipe.lpush(EVENTS_LIST_KEY, encoded)
            pipe.ltrim(EVENTS_LIST_KEY, 0, MAX_EVENTS - 1)
            pipe.publish(PUBSUB_CHANNEL, json.dumps({"type": "event", "data": event}, ensure_ascii=False))
            pipe.execute()
        except Exception as exc:
            logger.debug("Monitor emit_event error: %s", exc)

    def acquire_crawl_lock(self, ttl_seconds: int = 180) -> bool:
        """Acquire lock with short heartbeat TTL (3 min) so a killed/OOM worker auto-releases quickly."""
        try:
            return bool(self._redis.set(CRAWL_LOCK_KEY, self._now_iso(), nx=True, ex=ttl_seconds))
        except Exception:
            return True

    def refresh_crawl_lock(self, ttl_seconds: int = 180) -> None:
        """Extend lock TTL while the worker is actively progressing through a batch."""
        try:
            self._redis.expire(CRAWL_LOCK_KEY, ttl_seconds)
        except Exception:
            pass

    def release_crawl_lock(self) -> None:
        try:
            self._redis.delete(CRAWL_LOCK_KEY)
        except Exception:
            pass

    def is_crawl_running(self) -> bool:
        try:
            return bool(self._redis.exists(CRAWL_LOCK_KEY))
        except Exception:
            return False

    def get_snapshot(self) -> dict[str, Any]:
        try:
            now = datetime.now(timezone.utc)
            raw_workers = self._redis.hgetall(WORKERS_HASH_KEY)
            workers = []
            for v in raw_workers.values():
                w = json.loads(v)
                # If a running worker stopped heartbeating for > 3 min, mark it stale
                if w.get("status") == "running" and w.get("updated_at"):
                    try:
                        updated = datetime.fromisoformat(w["updated_at"])
                        if (now - updated).total_seconds() > 180:
                            w["status"] = "stale"
                            w["stage"] = "stale"
                    except ValueError:
                        pass
                workers.append(w)
            raw_events = self._redis.lrange(EVENTS_LIST_KEY, 0, 50)
            events = [json.loads(v) for v in raw_events]
            return {
                "crawl_running": self.is_crawl_running(),
                "workers": workers,
                "events": events,
            }
        except Exception as exc:
            logger.warning("Monitor get_snapshot error: %s", exc)
            return {"crawl_running": False, "workers": [], "events": []}
