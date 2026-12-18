from __future__ import annotations

from datetime import date, datetime
from pydantic import BaseModel, Field


class PlatformOut(BaseModel):
    slug: str
    name: str
    games_count: int = 0


class GamePlatformOut(BaseModel):
    slug: str
    name: str
    is_lead: bool = False
    release_date: date | None = None
    metascore: int | None = None
    metascore_count: int = 0
    userscore: float | None = None
    userscore_count: int = 0


class YouTubeLetsPlayOut(BaseModel):
    video_id: str | None = None
    title: str | None = None
    channel_name: str | None = None
    view_count: int | None = None
    duration_seconds: int | None = None
    video_url: str | None = None
    thumbnail_url: str | None = None
    transcript_source: str | None = None
    ai_conclusion: str | None = None
    status: str = "pending"
    error_message: str | None = None
    updated_at: datetime | None = None


class GameListItemOut(BaseModel):
    id: int
    slug: str
    title: str
    cover_url: str | None = None
    developer: str | None = None
    release_date: date | None = None
    genres: list[str] = Field(default_factory=list)
    best_metascore: int | None = None
    best_userscore: float | None = None
    platforms: list[GamePlatformOut] = Field(default_factory=list)
    has_youtube: bool = False
    has_critic_summary: bool = False
    has_user_summary: bool = False
    last_scraped_at: datetime | None = None


class GameListResponse(BaseModel):
    items: list[GameListItemOut]
    total: int
    page: int
    page_size: int
    total_pages: int


class SimilarGameOut(BaseModel):
    slug: str
    title: str
    cover_url: str | None = None
    best_metascore: int | None = None
    best_userscore: float | None = None
    genres: list[str] = Field(default_factory=list)
    similarity: float | None = None


class GameDetailOut(BaseModel):
    id: int
    slug: str
    title: str
    metacritic_url: str
    cover_url: str | None = None
    developer: str | None = None
    publisher: str | None = None
    description: str | None = None
    release_date: date | None = None
    genres: list[str] = Field(default_factory=list)
    trailer_url: str | None = None
    trailer_title: str | None = None
    best_metascore: int | None = None
    best_userscore: float | None = None
    platforms: list[GamePlatformOut] = Field(default_factory=list)

    critic_summary_pros: list[str] = Field(default_factory=list)
    critic_summary_cons: list[str] = Field(default_factory=list)
    critic_summary_text: str | None = None
    critic_reviews_count: int = 0

    user_summary_pros: list[str] = Field(default_factory=list)
    user_summary_cons: list[str] = Field(default_factory=list)
    user_summary_text: str | None = None
    user_reviews_count: int = 0

    llm_provider_used: str | None = None
    youtube_letsplay: YouTubeLetsPlayOut | None = None
    similar_games: list[SimilarGameOut] = Field(default_factory=list)
    last_scraped_at: datetime | None = None


class CrawlRunOut(BaseModel):
    id: int
    crawl_date: date
    trigger_type: str
    status: str
    target_count: int
    processed_count: int
    failed_count: int
    started_at: datetime
    finished_at: datetime | None = None
    error_message: str | None = None


class DailyStateOut(BaseModel):
    crawl_date: date
    new_releases_done: bool
    browse_offset: int
    games_processed_today: int


class TriggerCrawlRequest(BaseModel):
    batch_size: int = Field(default=20, ge=1, le=50)
