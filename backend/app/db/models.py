from __future__ import annotations

from datetime import date, datetime
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.database import Base

EMBEDDING_DIM = 384


class Game(Base):
    __tablename__ = "games"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    metacritic_id: Mapped[int | None] = mapped_column(BigInteger, unique=True, nullable=True, index=True)
    slug: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(500), nullable=False, index=True)
    metacritic_url: Mapped[str] = mapped_column(String(500), nullable=False)
    cover_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    developer: Mapped[str | None] = mapped_column(String(500), nullable=True)
    publisher: Mapped[str | None] = mapped_column(String(500), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    release_date: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    genres: Mapped[list[str]] = mapped_column(ARRAY(String(100)), default=list, nullable=False)
    trailer_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    trailer_title: Mapped[str | None] = mapped_column(String(500), nullable=True)

    # Denormalized best scores for fast catalog sorting
    best_metascore: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    best_userscore: Mapped[float | None] = mapped_column(Float, nullable=True, index=True)

    # AI-generated critic & user review summaries (separate)
    critic_summary_pros: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)
    critic_summary_cons: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)
    critic_summary_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    critic_reviews_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    user_summary_pros: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)
    user_summary_cons: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)
    user_summary_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    user_reviews_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    # Hash of review quotes so we skip re-running LLM when reviews haven't changed
    reviews_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    llm_provider_used: Mapped[str | None] = mapped_column(String(100), nullable=True)

    # Vector embedding for similar games search (pgvector)
    embedding: Mapped[Any] = mapped_column(Vector(EMBEDDING_DIM), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    last_scraped_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    platforms: Mapped[list[GamePlatform]] = relationship(
        back_populates="game", cascade="all, delete-orphan", lazy="selectin"
    )
    youtube_letsplay: Mapped[YouTubeLetsPlay | None] = relationship(
        back_populates="game", uselist=False, cascade="all, delete-orphan", lazy="selectin"
    )

    __table_args__ = (
        Index(
            "ix_games_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_with={"m": 16, "ef_construction": 64},
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )


class Platform(Base):
    __tablename__ = "platforms"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    metacritic_platform_id: Mapped[int | None] = mapped_column(BigInteger, unique=True, nullable=True)
    slug: Mapped[str] = mapped_column(String(100), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)

    game_links: Mapped[list[GamePlatform]] = relationship(back_populates="platform")


class GamePlatform(Base):
    __tablename__ = "game_platforms"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    game_id: Mapped[int] = mapped_column(ForeignKey("games.id", ondelete="CASCADE"), nullable=False, index=True)
    platform_id: Mapped[int] = mapped_column(ForeignKey("platforms.id", ondelete="CASCADE"), nullable=False, index=True)
    is_lead: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    release_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    metascore: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    metascore_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    userscore: Mapped[float | None] = mapped_column(Float, nullable=True, index=True)
    userscore_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    game: Mapped[Game] = relationship(back_populates="platforms")
    platform: Mapped[Platform] = relationship(back_populates="game_links", lazy="selectin")

    __table_args__ = (UniqueConstraint("game_id", "platform_id", name="uq_game_platform"),)


class YouTubeLetsPlay(Base):
    __tablename__ = "youtube_letsplays"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    game_id: Mapped[int] = mapped_column(
        ForeignKey("games.id", ondelete="CASCADE"), unique=True, nullable=False, index=True
    )
    video_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    title: Mapped[str | None] = mapped_column(String(500), nullable=True)
    channel_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    view_count: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    duration_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    video_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    thumbnail_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    transcript_source: Mapped[str | None] = mapped_column(String(32), nullable=True)  # captions | whisper | none
    transcript_excerpt: Mapped[str | None] = mapped_column(Text, nullable=True)
    ai_conclusion: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False)  # ok | no_video | no_transcript | failed
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    game: Mapped[Game] = relationship(back_populates="youtube_letsplay")


class DailyCrawlState(Base):
    """Tracks daily progress: New Releases first, then SEE ALL pagination offset, reset at midnight."""

    __tablename__ = "daily_crawl_state"

    crawl_date: Mapped[date] = mapped_column(Date, primary_key=True)
    new_releases_done: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    browse_offset: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    games_processed_today: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class CrawlRun(Base):
    __tablename__ = "crawl_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    crawl_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    trigger_type: Mapped[str] = mapped_column(String(32), nullable=False)  # scheduled | manual
    status: Mapped[str] = mapped_column(String(32), default="running", nullable=False)  # running | completed | failed
    target_count: Mapped[int] = mapped_column(Integer, default=20, nullable=False)
    processed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)


class DailyProcessedGame(Base):
    """Guarantees we don't re-process the same game twice on the same day."""

    __tablename__ = "daily_processed_games"

    crawl_date: Mapped[date] = mapped_column(Date, primary_key=True)
    game_id: Mapped[int] = mapped_column(ForeignKey("games.id", ondelete="CASCADE"), primary_key=True)
    run_id: Mapped[int | None] = mapped_column(ForeignKey("crawl_runs.id", ondelete="SET NULL"), nullable=True)
    processed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
