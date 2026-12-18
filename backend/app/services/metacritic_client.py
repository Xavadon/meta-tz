from __future__ import annotations

import logging
import random
import re
import time
from datetime import date
from typing import Any

from curl_cffi import requests as cffi_requests

from app.schemas.metacritic import MetacriticGameData, PlatformScore, ReviewItem

logger = logging.getLogger(__name__)

METACRITIC_WEB_BASE = "https://www.metacritic.com"
METACRITIC_API_BASE = "https://backend.metacritic.com"
METACRITIC_IMG_BASE = "https://www.metacritic.com/a/img"
DEFAULT_API_KEY = "1MOZgmNFxvmljaQR1X9KAij9Mo4xAY3u"


class MetacriticClientError(RuntimeError):
    """Raised when Metacritic returns an unrecoverable error."""


class MetacriticClient:
    """Client for Metacritic's internal JSON API + New Releases SSR block."""

    def __init__(
        self,
        delay_min: float = 0.8,
        delay_max: float = 1.6,
        proxy_url: str | None = None,
        timeout: float = 20.0,
    ) -> None:
        self.delay_min = delay_min
        self.delay_max = delay_max
        self.timeout = timeout
        self._api_key: str | None = None
        self._last_request_ts: float = 0.0

        proxies = {"http": proxy_url, "https": proxy_url} if proxy_url else None
        self._session = cffi_requests.Session(impersonate="chrome", proxies=proxies)

    def close(self) -> None:
        self._session.close()

    def __enter__(self) -> MetacriticClient:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    # ------------------------------------------------------------------
    # Low-level HTTP with polite rate-limiting & retry
    # ------------------------------------------------------------------

    def _sleep_if_needed(self) -> None:
        if self.delay_max <= 0:
            return
        now = time.monotonic()
        elapsed = now - self._last_request_ts
        target = random.uniform(self.delay_min, self.delay_max)
        if self._last_request_ts > 0 and elapsed < target:
            time.sleep(target - elapsed)
        self._last_request_ts = time.monotonic()

    def _request(
        self,
        url: str,
        *,
        accept_json: bool = True,
        max_retries: int = 3,
    ) -> cffi_requests.Response:
        headers = {
            "Accept-Language": "en-US,en;q=0.9",
            "Referer": f"{METACRITIC_WEB_BASE}/",
        }
        if accept_json:
            headers["Accept"] = "application/json"
            headers["Origin"] = METACRITIC_WEB_BASE
        else:
            headers["Accept"] = "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"

        last_exc: Exception | None = None
        for attempt in range(1, max_retries + 1):
            self._sleep_if_needed()
            try:
                resp = self._session.get(url, headers=headers, timeout=self.timeout)
                if resp.status_code == 200:
                    return resp
                if resp.status_code in (429, 500, 502, 503, 504):
                    backoff = (2 ** attempt) + random.uniform(0.5, 1.5)
                    logger.warning(
                        "Metacritic HTTP %s for %s (attempt %d/%d), sleeping %.1fs",
                        resp.status_code,
                        url.split("?")[0],
                        attempt,
                        max_retries,
                        backoff,
                    )
                    time.sleep(backoff)
                    continue
                return resp
            except Exception as exc:
                last_exc = exc
                backoff = (2 ** attempt) + random.uniform(0.3, 1.0)
                logger.warning(
                    "Metacritic request error (%s) for %s (attempt %d/%d), sleeping %.1fs",
                    exc,
                    url.split("?")[0],
                    attempt,
                    max_retries,
                    backoff,
                )
                time.sleep(backoff)

        raise MetacriticClientError(f"Failed to fetch {url} after {max_retries} attempts: {last_exc}")

    def _extract_api_key_from_html(self, html: str) -> str | None:
        match = re.search(r"apiKey=([a-zA-Z0-9_-]{20,})", html)
        if match:
            return match.group(1)
        return None

    def get_api_key(self, force_refresh: bool = False) -> str:
        if self._api_key and not force_refresh:
            return self._api_key
        try:
            resp = self._request(f"{METACRITIC_WEB_BASE}/game/", accept_json=False)
            key = self._extract_api_key_from_html(resp.text)
            if key:
                self._api_key = key
                logger.info("Extracted Metacritic apiKey from /game/ HTML")
                return key
        except Exception as exc:
            logger.warning("Could not refresh apiKey from HTML, using fallback: %s", exc)
        self._api_key = DEFAULT_API_KEY
        return self._api_key

    def _api_get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any] | None:
        """Call backend.metacritic.com with automatic apiKey injection and 401/403 refresh."""
        for refresh in (False, True):
            key = self.get_api_key(force_refresh=refresh)
            query = dict(params or {})
            query["apiKey"] = key
            qs = "&".join(f"{k}={v}" for k, v in query.items() if v is not None)
            url = f"{METACRITIC_API_BASE}{path}?{qs}"
            resp = self._request(url, accept_json=True)
            if resp.status_code == 200:
                return resp.json()
            if resp.status_code in (401, 403) and not refresh:
                logger.warning("Metacritic API %s on %s — refreshing apiKey", resp.status_code, path)
                continue
            if resp.status_code == 404:
                return None
            raise MetacriticClientError(f"Metacritic API HTTP {resp.status_code} on {path}")
        return None

    # ------------------------------------------------------------------
    # Discovery: Step 1 (New Releases block) & Step 2 (SEE ALL / New)
    # ------------------------------------------------------------------

    def get_new_releases(self, limit: int = 20) -> list[str]:
        """Parse slugs strictly from the 'New Releases' carousel on /game/."""
        resp = self._request(f"{METACRITIC_WEB_BASE}/game/", accept_json=False)
        if resp.status_code != 200:
            raise MetacriticClientError(f"Failed to load /game/: HTTP {resp.status_code}")

        html = resp.text
        key = self._extract_api_key_from_html(html)
        if key:
            self._api_key = key

        idx = html.find("New Releases")
        if idx < 0:
            raise MetacriticClientError("Could not locate 'New Releases' section on /game/")

        next_h2 = re.search(r"<h2[^>]*>", html[idx + 100 :])
        end = idx + 100 + next_h2.start() if next_h2 else idx + 200_000
        section_html = html[idx:end]

        slugs = list(dict.fromkeys(re.findall(r'href="/game/([a-z0-9-]+)/"', section_html)))
        logger.info("Found %d slugs in /game/ New Releases block", len(slugs))
        return slugs[:limit]

    def get_browse_new(self, offset: int = 0, limit: int = 24) -> tuple[list[str], int]:
        """Fetch slugs from SEE ALL (New) sorted by -releaseDate."""
        data = self._api_get(
            "/finder/metacritic/web",
            params={
                "sortBy": "-releaseDate",
                "productType": "games",
                "limit": limit,
                "offset": offset,
            },
        )
        if not data:
            return [], 0
        payload = data.get("data") or {}
        items = payload.get("items") or []
        total = int(payload.get("totalResults") or 0)
        slugs = [it["slug"] for it in items if it.get("slug")]
        return slugs, total

    # ------------------------------------------------------------------
    # Game details, per-platform scores, cover, trailer, reviews
    # ------------------------------------------------------------------

    @staticmethod
    def _parse_date(val: str | None) -> date | None:
        if not val:
            return None
        try:
            return date.fromisoformat(val[:10])
        except ValueError:
            return None

    @staticmethod
    def _build_cover_url(item: dict[str, Any]) -> str | None:
        images = item.get("images") or []
        if not images and isinstance(item.get("image"), dict):
            images = [item["image"]]

        # Prefer vertical cardImage, fallback to mainImage or first available
        priority = {"cardImage": 0, "mainImage": 1}
        sorted_imgs = sorted(images, key=lambda im: priority.get(im.get("typeName", ""), 99))
        for img in sorted_imgs:
            if not isinstance(img, dict):
                continue
            if img.get("imageUrl"):
                return img["imageUrl"]
            bucket_type = img.get("bucketType")
            bucket_path = img.get("bucketPath")
            if bucket_type and bucket_path:
                path = bucket_path if bucket_path.startswith("/") else f"/{bucket_path}"
                return f"{METACRITIC_IMG_BASE}/{bucket_type}{path}"
        return None

    @staticmethod
    def _extract_trailer(item: dict[str, Any]) -> tuple[str | None, str | None]:
        video = item.get("video")
        if not isinstance(video, dict):
            return None, None
        url = video.get("embedUrl") or video.get("manifestUrl") or video.get("url")
        title = video.get("videoTitle") or video.get("title")
        return url, title

    @staticmethod
    def _extract_companies(item: dict[str, Any]) -> tuple[str | None, str | None]:
        production = item.get("production") or {}
        companies = production.get("companies") or []
        devs: list[str] = []
        pubs: list[str] = []
        for comp in companies:
            name = (comp.get("name") or "").strip()
            if not name:
                continue
            ctype = (comp.get("typeName") or "").lower()
            if "developer" in ctype and name not in devs:
                devs.append(name)
            elif "publisher" in ctype and name not in pubs:
                pubs.append(name)
        return (", ".join(devs) or None), (", ".join(pubs) or None)

    def _get_platform_user_score(self, slug: str, platform_slug: str) -> tuple[float | None, int]:
        data = self._api_get(f"/reviews/metacritic/user/games/{slug}/platform/{platform_slug}/stats/web")
        if not data:
            return None, 0
        item = (data.get("data") or {}).get("item") or {}
        score = item.get("score")
        count = int(item.get("reviewCount") or 0)
        if score is None or (count == 0 and float(score) == 0.0):
            return None, count
        return float(score), count

    @staticmethod
    def _extract_platform_name(raw_platform: Any) -> str | None:
        if isinstance(raw_platform, dict):
            return raw_platform.get("name")
        if isinstance(raw_platform, str):
            return raw_platform
        return None

    def get_critic_reviews(self, slug: str, limit: int = 30) -> tuple[list[ReviewItem], int]:
        data = self._api_get(
            f"/reviews/metacritic/critic/games/{slug}/web",
            params={"offset": 0, "limit": limit},
        )
        if not data:
            return [], 0
        payload = data.get("data") or {}
        total = int(payload.get("totalResults") or 0)
        reviews: list[ReviewItem] = []
        for it in payload.get("items") or []:
            quote = (it.get("quote") or "").strip()
            if not quote:
                continue
            raw_plat = (
                it.get("reviewedProduct", {}).get("platform")
                if isinstance(it.get("reviewedProduct"), dict)
                else it.get("platform")
            )
            reviews.append(
                ReviewItem(
                    author=it.get("author"),
                    publication=it.get("publicationName"),
                    score=float(it["score"]) if it.get("score") is not None else None,
                    quote=quote,
                    platform=self._extract_platform_name(raw_plat),
                    date=it.get("date"),
                )
            )
        return reviews, total

    def get_user_reviews(self, slug: str, limit: int = 30) -> tuple[list[ReviewItem], int]:
        data = self._api_get(
            f"/reviews/metacritic/user/games/{slug}/web",
            params={"offset": 0, "limit": limit},
        )
        if not data:
            return [], 0
        payload = data.get("data") or {}
        total = int(payload.get("totalResults") or 0)
        reviews: list[ReviewItem] = []
        for it in payload.get("items") or []:
            quote = (it.get("quote") or "").strip()
            if not quote:
                continue
            reviews.append(
                ReviewItem(
                    author=it.get("author"),
                    score=float(it["score"]) if it.get("score") is not None else None,
                    quote=quote,
                    platform=self._extract_platform_name(it.get("platform")),
                    date=it.get("date"),
                    thumbs_up=it.get("thumbsUp"),
                )
            )
        return reviews, total

    def get_game_details(
        self,
        slug: str,
        *,
        include_reviews: bool = True,
        max_reviews: int = 25,
        fetch_all_platform_userscores: bool = True,
    ) -> MetacriticGameData | None:
        """Fetch full game metadata, per-platform metascore & userscore, and reviews."""
        page = self._api_get(f"/composer/metacritic/pages/games/{slug}/web")
        if not page:
            return None

        components = page.get("components") or []
        product_comp = next(
            (c for c in components if (c.get("meta") or {}).get("componentName") == "product"),
            components[0] if components else None,
        )
        if not product_comp:
            return None

        item = (product_comp.get("data") or {}).get("item") or {}
        if not item.get("title"):
            return None

        # Lead platform user-score-summary already present in page components
        uss_comp = next(
            (c for c in components if (c.get("meta") or {}).get("componentName") == "user-score-summary"),
            None,
        )
        lead_uss = ((uss_comp or {}).get("data") or {}).get("item") or {}
        lead_uss_platform_slug: str | None = None
        if lead_uss.get("url"):
            m = re.search(r"platform=([a-z0-9-]+)", lead_uss["url"])
            if m:
                lead_uss_platform_slug = m.group(1)

        platforms: list[PlatformScore] = []
        raw_platforms = item.get("platforms") or []
        for p in raw_platforms:
            p_slug = p.get("slug") or re.sub(r"[^a-z0-9]+", "-", (p.get("name") or "").lower()).strip("-")
            if not p_slug:
                continue
            cs = p.get("criticScoreSummary") or {}
            metascore = int(cs["score"]) if cs.get("score") is not None else None
            metascore_count = int(cs.get("reviewCount") or 0)

            userscore: float | None = None
            userscore_count = 0
            is_lead = bool(p.get("isLeadPlatform"))

            if p_slug == lead_uss_platform_slug or (is_lead and lead_uss_platform_slug is None):
                userscore_count = int(lead_uss.get("reviewCount") or 0)
                if lead_uss.get("score") is not None and not (
                    userscore_count == 0 and float(lead_uss["score"]) == 0.0
                ):
                    userscore = float(lead_uss["score"])
            elif fetch_all_platform_userscores:
                userscore, userscore_count = self._get_platform_user_score(slug, p_slug)

            platforms.append(
                PlatformScore(
                    platform_id=p.get("id"),
                    slug=p_slug,
                    name=p.get("name") or p_slug,
                    is_lead=is_lead,
                    release_date=self._parse_date(p.get("releaseDate")),
                    metascore=metascore,
                    metascore_count=metascore_count,
                    userscore=userscore,
                    userscore_count=userscore_count,
                )
            )

        developer, publisher = self._extract_companies(item)
        trailer_url, trailer_title = self._extract_trailer(item)
        genres = [g["name"] for g in (item.get("genres") or []) if isinstance(g, dict) and g.get("name")]

        critic_reviews: list[ReviewItem] = []
        user_reviews: list[ReviewItem] = []
        total_critic = 0
        total_user = 0
        if include_reviews:
            critic_reviews, total_critic = self.get_critic_reviews(slug, limit=max_reviews)
            user_reviews, total_user = self.get_user_reviews(slug, limit=max_reviews)

        return MetacriticGameData(
            metacritic_id=item.get("id"),
            slug=slug,
            title=item["title"],
            metacritic_url=f"{METACRITIC_WEB_BASE}/game/{slug}/",
            cover_url=self._build_cover_url(item),
            developer=developer,
            publisher=publisher,
            description=(item.get("description") or "").strip() or None,
            release_date=self._parse_date(item.get("releaseDate")),
            genres=genres,
            trailer_url=trailer_url,
            trailer_title=trailer_title,
            platforms=platforms,
            critic_reviews=critic_reviews,
            user_reviews=user_reviews,
            total_critic_reviews=total_critic,
            total_user_reviews=total_user,
        )
