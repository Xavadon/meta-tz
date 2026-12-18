from __future__ import annotations

from datetime import date
from pydantic import BaseModel, Field


class PlatformScore(BaseModel):
    platform_id: int | None = None
    slug: str
    name: str
    is_lead: bool = False
    release_date: date | None = None
    metascore: int | None = None
    metascore_count: int = 0
    userscore: float | None = None
    userscore_count: int = 0


class ReviewItem(BaseModel):
    author: str | None = None
    publication: str | None = None
    score: float | None = None
    quote: str
    platform: str | None = None
    date: str | None = None
    thumbs_up: int | None = None


class MetacriticGameData(BaseModel):
    metacritic_id: int | None = None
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
    platforms: list[PlatformScore] = Field(default_factory=list)
    critic_reviews: list[ReviewItem] = Field(default_factory=list)
    user_reviews: list[ReviewItem] = Field(default_factory=list)
    total_critic_reviews: int = 0
    total_user_reviews: int = 0

    @property
    def best_metascore(self) -> int | None:
        scores = [p.metascore for p in self.platforms if p.metascore is not None]
        return max(scores) if scores else None

    @property
    def best_userscore(self) -> float | None:
        scores = [p.userscore for p in self.platforms if p.userscore is not None]
        return max(scores) if scores else None
