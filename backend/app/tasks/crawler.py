from __future__ import annotations

import logging
import socket
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.celery_app import celery_app
from app.config import settings
from app.db.database import SyncSessionLocal, init_db_sync
from app.db.models import (
    CrawlRun,
    DailyCrawlState,
    DailyProcessedGame,
    Game,
    GamePlatform,
    Platform,
    YouTubeLetsPlay,
)
from app.schemas.metacritic import MetacriticGameData
from app.services.embeddings import build_game_embedding_text, compute_embedding
from app.services.llm_router import compute_reviews_hash, llm_router
from app.services.metacritic_client import MetacriticClient
from app.services.monitor import LiveMonitor
from app.services.youtube_service import youtube_service

logger = logging.getLogger(__name__)


def _get_or_create_daily_state(db: Session, today: date) -> DailyCrawlState:
    state = db.get(DailyCrawlState, today)
    if state is None:
        state = DailyCrawlState(
            crawl_date=today,
            new_releases_done=False,
            browse_offset=0,
            games_processed_today=0,
        )
        db.add(state)
        db.flush()
    return state


def _get_processed_slugs_today(db: Session, today: date) -> set[str]:
    stmt = (
        select(Game.slug)
        .join(DailyProcessedGame, DailyProcessedGame.game_id == Game.id)
        .where(DailyProcessedGame.crawl_date == today)
    )
    return set(db.scalars(stmt).all())


def _discover_batch_slugs(
    client: MetacriticClient,
    state: DailyCrawlState,
    already_done: set[str],
    batch_size: int,
) -> list[str]:
    """Daily cycle: New Releases block first, then paginate SEE ALL (New)."""
    selected: list[str] = []
    seen = set(already_done)

    # Phase 1: New Releases block from /game/
    if not state.new_releases_done:
        nr_slugs = client.get_new_releases(limit=40)
        remaining_nr = [s for s in nr_slugs if s not in seen]
        for s in remaining_nr:
            if len(selected) >= batch_size:
                break
            selected.append(s)
            seen.add(s)
        # Mark New Releases done once all slugs from the block have been taken
        if len(remaining_nr) <= len(selected):
            state.new_releases_done = True

    # Phase 2: SEE ALL / New pagination
    max_pages = 10
    pages_checked = 0
    while len(selected) < batch_size and pages_checked < max_pages:
        page_slugs, total = client.get_browse_new(offset=state.browse_offset, limit=24)
        if not page_slugs:
            break
        state.browse_offset += len(page_slugs)
        pages_checked += 1
        for s in page_slugs:
            if s not in seen:
                selected.append(s)
                seen.add(s)
                if len(selected) >= batch_size:
                    break
        if state.browse_offset >= total:
            break

    return selected


def _upsert_game_and_platforms(db: Session, data: MetacriticGameData) -> Game:
    game = db.scalar(select(Game).where(Game.slug == data.slug))
    if game is None:
        game = Game(
            metacritic_id=data.metacritic_id,
            slug=data.slug,
            title=data.title,
            metacritic_url=data.metacritic_url,
        )
        db.add(game)

    game.metacritic_id = data.metacritic_id or game.metacritic_id
    game.title = data.title
    game.metacritic_url = data.metacritic_url
    game.cover_url = data.cover_url or game.cover_url
    game.developer = data.developer or game.developer
    game.publisher = data.publisher or game.publisher
    game.description = data.description or game.description
    game.release_date = data.release_date or game.release_date
    game.genres = data.genres or game.genres
    game.trailer_url = data.trailer_url or game.trailer_url
    game.trailer_title = data.trailer_title or game.trailer_title
    game.best_metascore = data.best_metascore
    game.best_userscore = data.best_userscore
    game.critic_reviews_count = data.total_critic_reviews
    game.user_reviews_count = data.total_user_reviews
    game.last_scraped_at = datetime.now(timezone.utc)
    db.flush()

    existing_links = {gp.platform.slug: gp for gp in game.platforms if gp.platform}
    for p_data in data.platforms:
        platform = db.scalar(select(Platform).where(Platform.slug == p_data.slug))
        if platform is None:
            platform = Platform(
                metacritic_platform_id=p_data.platform_id,
                slug=p_data.slug,
                name=p_data.name,
            )
            db.add(platform)
            db.flush()

        gp = existing_links.get(p_data.slug)
        if gp is None:
            gp = GamePlatform(game_id=game.id, platform_id=platform.id)
            db.add(gp)

        gp.is_lead = p_data.is_lead
        gp.release_date = p_data.release_date
        gp.metascore = p_data.metascore
        gp.metascore_count = p_data.metascore_count
        gp.userscore = p_data.userscore
        gp.userscore_count = p_data.userscore_count

    db.flush()
    return game


def _upsert_youtube(db: Session, game: Game, yt_result) -> None:
    record = db.scalar(select(YouTubeLetsPlay).where(YouTubeLetsPlay.game_id == game.id))
    if record is None:
        record = YouTubeLetsPlay(game_id=game.id)
        db.add(record)

    record.video_id = yt_result.video_id or record.video_id
    record.title = yt_result.title or record.title
    record.channel_name = yt_result.channel_name or record.channel_name
    record.view_count = yt_result.view_count if yt_result.view_count is not None else record.view_count
    record.duration_seconds = yt_result.duration_seconds or record.duration_seconds
    record.video_url = yt_result.video_url or record.video_url
    record.thumbnail_url = yt_result.thumbnail_url or record.thumbnail_url
    record.transcript_source = yt_result.transcript_source
    record.transcript_excerpt = yt_result.transcript_excerpt or record.transcript_excerpt
    record.ai_conclusion = yt_result.ai_conclusion or record.ai_conclusion
    record.status = yt_result.status
    record.error_message = yt_result.error_message
    db.flush()


@celery_app.task(name="app.tasks.crawler.run_crawl_batch", bind=True)
def run_crawl_batch(self, trigger_type: str = "scheduled", batch_size: int | None = None) -> dict:
    """Hourly (or manually triggered) crawl of up to `batch_size` (default 20) games not yet processed today."""
    batch_size = batch_size or settings.crawl_batch_size
    worker_id = f"{socket.gethostname()}:{self.request.id[:8] if self.request.id else 'local'}"
    monitor = LiveMonitor()

    if not monitor.acquire_crawl_lock():
        monitor.emit_event(
            f"Пропуск запуска ({trigger_type}): предыдущий батч ещё выполняется",
            level="warning",
            worker_id=worker_id,
            stage="locked",
        )
        return {"status": "already_running"}

    init_db_sync()
    today = datetime.now(timezone.utc).date()
    run_id: int | None = None

    try:
        with SyncSessionLocal() as db:
            state = _get_or_create_daily_state(db, today)
            already_done = _get_processed_slugs_today(db, today)

            run = CrawlRun(
                crawl_date=today,
                trigger_type=trigger_type,
                status="running",
                target_count=batch_size,
            )
            db.add(run)
            db.commit()
            run_id = run.id

            monitor.set_worker_state(
                worker_id,
                status="running",
                run_id=run_id,
                stage="discovering",
                progress_current=0,
                progress_total=batch_size,
            )
            monitor.emit_event(
                f"Старт батча #{run_id} ({trigger_type}), цель: {batch_size} игр за {today}",
                worker_id=worker_id,
                run_id=run_id,
                stage="discovering",
            )

            with MetacriticClient(
                delay_min=settings.metacritic_request_delay_min,
                delay_max=settings.metacritic_request_delay_max,
                proxy_url=settings.metacritic_proxy_url or None,
            ) as mc:
                slugs = _discover_batch_slugs(mc, state, already_done, batch_size)
                db.commit()

                total = len(slugs)
                run.target_count = total
                db.commit()

                monitor.emit_event(
                    f"Выбрано {total} новых игр (New Releases done={state.new_releases_done}, browse_offset={state.browse_offset})",
                    worker_id=worker_id,
                    run_id=run_id,
                    stage="discovering",
                )

                for idx, slug in enumerate(slugs, 1):
                    try:
                        # 1. Scrape Metacritic game + per-platform scores + reviews
                        monitor.set_worker_state(
                            worker_id,
                            status="running",
                            run_id=run_id,
                            current_game=slug,
                            stage="scraping",
                            progress_current=idx,
                            progress_total=total,
                        )
                        game_data = mc.get_game_details(slug, include_reviews=True, max_reviews=25)
                        if not game_data:
                            run.failed_count += 1
                            db.commit()
                            monitor.emit_event(
                                f"[{idx}/{total}] {slug}: страница не найдена",
                                level="warning",
                                worker_id=worker_id,
                                run_id=run_id,
                                game_slug=slug,
                                stage="scraping",
                            )
                            continue

                        game = _upsert_game_and_platforms(db, game_data)

                        # 2. LLM summaries (only if reviews changed or missing)
                        new_hash = compute_reviews_hash(game_data.critic_reviews, game_data.user_reviews)
                        has_reviews = bool(game_data.critic_reviews or game_data.user_reviews)
                        needs_llm = has_reviews and (
                            game.reviews_hash != new_hash
                            or (game_data.critic_reviews and not game.critic_summary_text)
                            or (game_data.user_reviews and not game.user_summary_text)
                        )
                        if needs_llm:
                            monitor.set_worker_state(
                                worker_id,
                                status="running",
                                run_id=run_id,
                                current_game=game.title,
                                stage="summarizing",
                                progress_current=idx,
                                progress_total=total,
                            )
                            try:
                                summary = llm_router.summarize_reviews(
                                    game_title=game.title,
                                    critic_reviews=game_data.critic_reviews,
                                    user_reviews=game_data.user_reviews,
                                )
                                game.critic_summary_pros = summary.critic_pros
                                game.critic_summary_cons = summary.critic_cons
                                game.critic_summary_text = summary.critic_summary
                                game.user_summary_pros = summary.user_pros
                                game.user_summary_cons = summary.user_cons
                                game.user_summary_text = summary.user_summary
                                game.reviews_hash = new_hash
                                game.llm_provider_used = summary.provider
                            except Exception as llm_exc:
                                monitor.emit_event(
                                    f"[{idx}/{total}] {game.title}: ошибка LLM ({str(llm_exc)[:120]})",
                                    level="warning",
                                    worker_id=worker_id,
                                    run_id=run_id,
                                    game_slug=slug,
                                    stage="summarizing",
                                )

                        # 3. Local vector embedding for similar games
                        monitor.set_worker_state(
                            worker_id,
                            status="running",
                            run_id=run_id,
                            current_game=game.title,
                            stage="embedding",
                            progress_current=idx,
                            progress_total=total,
                        )
                        try:
                            emb_text = build_game_embedding_text(
                                title=game.title,
                                genres=game.genres,
                                developer=game.developer,
                                description=game.description,
                                critic_summary=game.critic_summary_text,
                                user_summary=game.user_summary_text,
                            )
                            game.embedding = compute_embedding(emb_text)
                        except Exception as emb_exc:
                            logger.warning("Embedding failed for %s: %s", slug, emb_exc)

                        # 4. YouTube let's play (fault-isolated — never fails the game!)
                        existing_yt = db.scalar(select(YouTubeLetsPlay).where(YouTubeLetsPlay.game_id == game.id))
                        fresh_cutoff = datetime.now(timezone.utc) - timedelta(days=7)
                        should_fetch_yt = (
                            existing_yt is None
                            or existing_yt.status != "ok"
                            or (existing_yt.updated_at is not None and existing_yt.updated_at < fresh_cutoff)
                        )
                        if should_fetch_yt:
                            monitor.set_worker_state(
                                worker_id,
                                status="running",
                                run_id=run_id,
                                current_game=game.title,
                                stage="youtube",
                                progress_current=idx,
                                progress_total=total,
                            )
                            yt_res = youtube_service.process_game_letsplay(game.title, llm_router=llm_router)
                            _upsert_youtube(db, game, yt_res)
                            if yt_res.status != "ok":
                                monitor.emit_event(
                                    f"[{idx}/{total}] {game.title}: YouTube ({yt_res.status}) — игра сохранена",
                                    level="warning",
                                    worker_id=worker_id,
                                    run_id=run_id,
                                    game_slug=slug,
                                    stage="youtube",
                                )

                        # 5. Mark processed for today & commit
                        already_marked = db.get(DailyProcessedGame, (today, game.id))
                        if already_marked is None:
                            db.add(DailyProcessedGame(crawl_date=today, game_id=game.id, run_id=run_id))
                            state.games_processed_today += 1
                        run.processed_count += 1
                        db.commit()

                        monitor.emit_event(
                            f"[{idx}/{total}] Готово: {game.title} (M:{game.best_metascore or '-'} / U:{game.best_userscore or '-'})",
                            level="info",
                            worker_id=worker_id,
                            run_id=run_id,
                            game_slug=slug,
                            stage="done",
                        )
                    except Exception as game_exc:
                        db.rollback()
                        run = db.get(CrawlRun, run_id)
                        if run:
                            run.failed_count += 1
                            db.commit()
                        logger.exception("Failed processing game %s", slug)
                        monitor.emit_event(
                            f"[{idx}/{total}] Ошибка на {slug}: {str(game_exc)[:150]}",
                            level="error",
                            worker_id=worker_id,
                            run_id=run_id,
                            game_slug=slug,
                            stage="error",
                        )

            run = db.get(CrawlRun, run_id)
            if run:
                run.status = "completed"
                run.finished_at = datetime.now(timezone.utc)
                db.commit()

            monitor.emit_event(
                f"Батч #{run_id} завершён: обработано {run.processed_count}, ошибок {run.failed_count}",
                level="info",
                worker_id=worker_id,
                run_id=run_id,
                stage="completed",
            )
            return {
                "status": "completed",
                "run_id": run_id,
                "processed": run.processed_count,
                "failed": run.failed_count,
            }
    except Exception as exc:
        logger.exception("Fatal error in run_crawl_batch")
        if run_id is not None:
            try:
                with SyncSessionLocal() as db:
                    run = db.get(CrawlRun, run_id)
                    if run:
                        run.status = "failed"
                        run.error_message = str(exc)[:500]
                        run.finished_at = datetime.now(timezone.utc)
                        db.commit()
            except Exception:
                pass
        monitor.emit_event(f"Критическая ошибка батча: {str(exc)[:200]}", level="error", worker_id=worker_id, run_id=run_id)
        raise
    finally:
        monitor.set_worker_state(worker_id, status="idle", run_id=run_id, stage="idle")
        monitor.release_crawl_lock()
