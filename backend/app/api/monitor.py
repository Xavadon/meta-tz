from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone

import redis.asyncio as aioredis
from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db.database import get_async_session
from app.db.models import CrawlRun, DailyCrawlState, Game, YouTubeLetsPlay
from app.schemas.api import CrawlRunOut, DailyStateOut, TriggerCrawlRequest
from app.services.monitor import PUBSUB_CHANNEL, LiveMonitor
from app.tasks.crawler import run_crawl_batch

router = APIRouter(prefix="/api/monitor", tags=["monitor"])


@router.get("/status")
async def get_monitor_status(db: AsyncSession = Depends(get_async_session)) -> dict:
    monitor = LiveMonitor()
    snapshot = monitor.get_snapshot()

    total_games = int((await db.execute(select(func.count(Game.id)))).scalar_one() or 0)
    total_youtube = int(
        (await db.execute(select(func.count(YouTubeLetsPlay.id)).where(YouTubeLetsPlay.status == "ok"))).scalar_one()
        or 0
    )

    today = datetime.now(timezone.utc).date()
    daily = await db.get(DailyCrawlState, today)
    daily_out = (
        DailyStateOut(
            crawl_date=daily.crawl_date,
            new_releases_done=daily.new_releases_done,
            browse_offset=daily.browse_offset,
            games_processed_today=daily.games_processed_today,
        ).model_dump(mode="json")
        if daily
        else DailyStateOut(
            crawl_date=today,
            new_releases_done=False,
            browse_offset=0,
            games_processed_today=0,
        ).model_dump(mode="json")
    )

    runs_rows = (await db.execute(select(CrawlRun).order_by(desc(CrawlRun.started_at)).limit(15))).scalars().all()
    runs_out = [
        CrawlRunOut(
            id=r.id,
            crawl_date=r.crawl_date,
            trigger_type=r.trigger_type,
            status=r.status,
            target_count=r.target_count,
            processed_count=r.processed_count,
            failed_count=r.failed_count,
            started_at=r.started_at,
            finished_at=r.finished_at,
            error_message=r.error_message,
        ).model_dump(mode="json")
        for r in runs_rows
    ]

    return {
        "total_games": total_games,
        "total_youtube_ok": total_youtube,
        "daily_state": daily_out,
        "crawl_running": snapshot["crawl_running"],
        "workers": snapshot["workers"],
        "events": snapshot["events"],
        "recent_runs": runs_out,
    }


@router.post("/trigger")
async def trigger_manual_crawl(body: TriggerCrawlRequest | None = None) -> dict:
    monitor = LiveMonitor()
    if monitor.is_crawl_running():
        return {"status": "already_running", "message": "Сбор уже выполняется"}

    batch_size = body.batch_size if body else settings.crawl_batch_size
    task = run_crawl_batch.delay(trigger_type="manual", batch_size=batch_size)
    monitor.emit_event(
        f"Ручной запуск сбора ({batch_size} игр) поставлен в очередь (task {task.id[:8]})",
        level="info",
        worker_id="api",
        stage="queued",
    )
    return {"status": "queued", "task_id": task.id, "batch_size": batch_size}


@router.get("/stream")
async def stream_monitor_events(request: Request) -> StreamingResponse:
    """Server-Sent Events (SSE) stream of live worker state and crawl logs from Redis Pub/Sub."""

    async def event_generator():
        r = aioredis.from_url(settings.redis_url, decode_responses=True)
        pubsub = r.pubsub()
        try:
            await pubsub.subscribe(PUBSUB_CHANNEL)
            # Send initial connected ping
            yield f"data: {json.dumps({'type': 'connected'})}\n\n"
            while True:
                if await request.is_disconnected():
                    break
                msg = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
                if msg and msg.get("type") == "message":
                    yield f"data: {msg['data']}\n\n"
                else:
                    # Keep-alive comment every ~15 loops
                    await asyncio.sleep(0.2)
        except asyncio.CancelledError:
            pass
        finally:
            try:
                await pubsub.unsubscribe(PUBSUB_CHANNEL)
                await pubsub.aclose()
                await r.aclose()
            except Exception:
                pass

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
