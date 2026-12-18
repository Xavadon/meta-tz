from __future__ import annotations

import math
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import asc, desc, func, nulls_last, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.database import get_async_session
from app.db.models import Game, GamePlatform, Platform
from app.schemas.api import (
    GameDetailOut,
    GameListItemOut,
    GameListResponse,
    GamePlatformOut,
    PlatformOut,
    SimilarGameOut,
    YouTubeLetsPlayOut,
)

router = APIRouter(prefix="/api", tags=["games"])


def _serialize_platforms(game: Game) -> list[GamePlatformOut]:
    out = [
        GamePlatformOut(
            slug=gp.platform.slug,
            name=gp.platform.name,
            is_lead=gp.is_lead,
            release_date=gp.release_date,
            metascore=gp.metascore,
            metascore_count=gp.metascore_count,
            userscore=gp.userscore,
            userscore_count=gp.userscore_count,
        )
        for gp in game.platforms
        if gp.platform is not None
    ]
    out.sort(key=lambda p: (not p.is_lead, -(p.metascore or -1), p.name))
    return out


@router.get("/platforms", response_model=list[PlatformOut])
async def list_platforms(db: AsyncSession = Depends(get_async_session)) -> list[PlatformOut]:
    stmt = (
        select(Platform.slug, Platform.name, func.count(GamePlatform.id).label("cnt"))
        .join(GamePlatform, GamePlatform.platform_id == Platform.id)
        .group_by(Platform.id)
        .order_by(desc("cnt"), asc(Platform.name))
    )
    rows = (await db.execute(stmt)).all()
    return [PlatformOut(slug=r.slug, name=r.name, games_count=r.cnt) for r in rows]


@router.get("/games", response_model=GameListResponse)
async def list_games(
    search: str | None = Query(default=None, description="Поиск по названию игры"),
    platform: str | None = Query(default=None, description="Фильтр по slug платформы"),
    sort_by: Literal["metascore", "userscore", "release_date", "updated_at"] = Query(default="metascore"),
    order: Literal["desc", "asc"] = Query(default="desc"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=60),
    db: AsyncSession = Depends(get_async_session),
) -> GameListResponse:
    base_stmt = select(Game)
    count_stmt = select(func.count(func.distinct(Game.id)))

    if search and search.strip():
        pattern = f"%{search.strip()}%"
        base_stmt = base_stmt.where(Game.title.ilike(pattern))
        count_stmt = count_stmt.where(Game.title.ilike(pattern))

    if platform and platform.strip():
        plat_slug = platform.strip()
        base_stmt = (
            base_stmt.join(GamePlatform, GamePlatform.game_id == Game.id)
            .join(Platform, Platform.id == GamePlatform.platform_id)
            .where(Platform.slug == plat_slug)
        )
        count_stmt = (
            count_stmt.join(GamePlatform, GamePlatform.game_id == Game.id)
            .join(Platform, Platform.id == GamePlatform.platform_id)
            .where(Platform.slug == plat_slug)
        )
        sort_col_map = {
            "metascore": GamePlatform.metascore,
            "userscore": GamePlatform.userscore,
            "release_date": Game.release_date,
            "updated_at": Game.last_scraped_at,
        }
    else:
        sort_col_map = {
            "metascore": Game.best_metascore,
            "userscore": Game.best_userscore,
            "release_date": Game.release_date,
            "updated_at": Game.last_scraped_at,
        }

    sort_col = sort_col_map[sort_by]
    order_expr = nulls_last(desc(sort_col) if order == "desc" else asc(sort_col))

    total = int((await db.execute(count_stmt)).scalar_one() or 0)
    total_pages = max(1, math.ceil(total / page_size))

    stmt = (
        base_stmt.options(
            selectinload(Game.platforms).selectinload(GamePlatform.platform),
            selectinload(Game.youtube_letsplay),
        )
        .order_by(order_expr, desc(Game.id))
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    games = (await db.execute(stmt)).scalars().unique().all()

    items = [
        GameListItemOut(
            id=g.id,
            slug=g.slug,
            title=g.title,
            cover_url=g.cover_url,
            developer=g.developer,
            release_date=g.release_date,
            genres=g.genres or [],
            best_metascore=g.best_metascore,
            best_userscore=g.best_userscore,
            platforms=_serialize_platforms(g),
            has_youtube=bool(g.youtube_letsplay and g.youtube_letsplay.video_url),
            has_critic_summary=bool(g.critic_summary_text),
            has_user_summary=bool(g.user_summary_text),
            last_scraped_at=g.last_scraped_at,
        )
        for g in games
    ]
    return GameListResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.get("/games/{slug}", response_model=GameDetailOut)
async def get_game_detail(slug: str, db: AsyncSession = Depends(get_async_session)) -> GameDetailOut:
    stmt = (
        select(Game)
        .where(Game.slug == slug)
        .options(
            selectinload(Game.platforms).selectinload(GamePlatform.platform),
            selectinload(Game.youtube_letsplay),
        )
    )
    game = (await db.execute(stmt)).scalar_one_or_none()
    if game is None:
        raise HTTPException(status_code=404, detail="Game not found")

    # Find similar games using pgvector cosine distance (with genre fallback)
    similar: list[SimilarGameOut] = []
    if game.embedding is not None:
        dist_expr = Game.embedding.cosine_distance(game.embedding).label("dist")
        sim_stmt = (
            select(Game, dist_expr)
            .where(Game.id != game.id, Game.embedding.is_not(None))
            .order_by(asc(dist_expr))
            .limit(6)
        )
        rows = (await db.execute(sim_stmt)).all()
        for sg, dist in rows:
            similarity = round(max(0.0, 1.0 - float(dist)), 3) if dist is not None else None
            similar.append(
                SimilarGameOut(
                    slug=sg.slug,
                    title=sg.title,
                    cover_url=sg.cover_url,
                    best_metascore=sg.best_metascore,
                    best_userscore=sg.best_userscore,
                    genres=sg.genres or [],
                    similarity=similarity,
                )
            )
    elif game.genres:
        fallback_stmt = (
            select(Game)
            .where(Game.id != game.id, Game.genres.overlap(game.genres))
            .order_by(nulls_last(desc(Game.best_metascore)))
            .limit(6)
        )
        for sg in (await db.execute(fallback_stmt)).scalars().all():
            similar.append(
                SimilarGameOut(
                    slug=sg.slug,
                    title=sg.title,
                    cover_url=sg.cover_url,
                    best_metascore=sg.best_metascore,
                    best_userscore=sg.best_userscore,
                    genres=sg.genres or [],
                )
            )

    yt_out = None
    if game.youtube_letsplay:
        yt = game.youtube_letsplay
        yt_out = YouTubeLetsPlayOut(
            video_id=yt.video_id,
            title=yt.title,
            channel_name=yt.channel_name,
            view_count=yt.view_count,
            duration_seconds=yt.duration_seconds,
            video_url=yt.video_url,
            thumbnail_url=yt.thumbnail_url,
            transcript_source=yt.transcript_source,
            ai_conclusion=yt.ai_conclusion,
            status=yt.status,
            error_message=yt.error_message,
            updated_at=yt.updated_at,
        )

    return GameDetailOut(
        id=game.id,
        slug=game.slug,
        title=game.title,
        metacritic_url=game.metacritic_url,
        cover_url=game.cover_url,
        developer=game.developer,
        publisher=game.publisher,
        description=game.description,
        release_date=game.release_date,
        genres=game.genres or [],
        trailer_url=game.trailer_url,
        trailer_title=game.trailer_title,
        best_metascore=game.best_metascore,
        best_userscore=game.best_userscore,
        platforms=_serialize_platforms(game),
        critic_summary_pros=game.critic_summary_pros or [],
        critic_summary_cons=game.critic_summary_cons or [],
        critic_summary_text=game.critic_summary_text,
        critic_reviews_count=game.critic_reviews_count,
        user_summary_pros=game.user_summary_pros or [],
        user_summary_cons=game.user_summary_cons or [],
        user_summary_text=game.user_summary_text,
        user_reviews_count=game.user_reviews_count,
        llm_provider_used=game.llm_provider_used,
        youtube_letsplay=yt_out,
        similar_games=similar,
        last_scraped_at=game.last_scraped_at,
    )
