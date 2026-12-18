from __future__ import annotations

import logging
import os
import re
import tempfile
from pathlib import Path
from typing import Any

import httpx
from pydantic import BaseModel

from app.config import settings

logger = logging.getLogger(__name__)

EXCLUDE_TITLE_RE = re.compile(
    r"\b(official trailer|launch trailer|teaser|soundtrack|ost|full album|no commentary)\b",
    re.I,
)


class YouTubeVideoCandidate(BaseModel):
    video_id: str
    title: str
    channel_name: str | None = None
    view_count: int = 0
    duration_seconds: int | None = None
    video_url: str
    thumbnail_url: str | None = None


class YouTubeLetsPlayResult(BaseModel):
    video_id: str | None = None
    title: str | None = None
    channel_name: str | None = None
    view_count: int | None = None
    duration_seconds: int | None = None
    video_url: str | None = None
    thumbnail_url: str | None = None
    transcript_source: str | None = None  # captions | whisper | none
    transcript_excerpt: str | None = None
    ai_conclusion: str | None = None
    status: str = "failed"  # ok | no_video | no_transcript | failed
    error_message: str | None = None


class YouTubeService:
    """Finds the most popular YouTube let's play, extracts transcript (captions -> Groq Whisper), and summarizes."""

    def _base_ytdlp_opts(self) -> dict[str, Any]:
        opts: dict[str, Any] = {
            "quiet": True,
            "no_warnings": True,
            "ignoreerrors": True,
            "socket_timeout": 20,
        }
        if settings.youtube_cookies_file and Path(settings.youtube_cookies_file).is_file():
            opts["cookiefile"] = settings.youtube_cookies_file
        if settings.youtube_proxy_url:
            opts["proxy"] = settings.youtube_proxy_url
        return opts

    def search_popular_letsplay(self, game_title: str, max_results: int = 10) -> YouTubeVideoCandidate | None:
        candidate = self._search_via_ytdlp(game_title, max_results=max_results)
        if candidate:
            return candidate
        if settings.youtube_api_key:
            logger.info("Falling back to YouTube Data API v3 for %s", game_title)
            return self._search_via_api(game_title, max_results=max_results)
        return None

    def _pick_best_candidate(self, entries: list[dict[str, Any]]) -> YouTubeVideoCandidate | None:
        preferred: list[YouTubeVideoCandidate] = []
        fallback: list[YouTubeVideoCandidate] = []

        for entry in entries:
            if not isinstance(entry, dict):
                continue
            vid = entry.get("id")
            title = (entry.get("title") or "").strip()
            if not vid or not title or len(vid) != 11:
                continue

            duration = entry.get("duration")
            duration_int = int(duration) if isinstance(duration, (int, float)) else None
            # Skip very short clips / Shorts (< 2 min)
            if duration_int is not None and duration_int < 120:
                continue

            views = entry.get("view_count")
            view_int = int(views) if isinstance(views, (int, float)) else 0
            thumb = entry.get("thumbnail")
            if not thumb and isinstance(entry.get("thumbnails"), list) and entry["thumbnails"]:
                thumb = entry["thumbnails"][-1].get("url")
            if not thumb:
                thumb = f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"

            cand = YouTubeVideoCandidate(
                video_id=vid,
                title=title,
                channel_name=entry.get("channel") or entry.get("uploader"),
                view_count=view_int,
                duration_seconds=duration_int,
                video_url=f"https://www.youtube.com/watch?v={vid}",
                thumbnail_url=thumb,
            )

            if EXCLUDE_TITLE_RE.search(title):
                fallback.append(cand)
            else:
                preferred.append(cand)

        pool = preferred or fallback
        if not pool:
            return None
        pool.sort(key=lambda c: c.view_count, reverse=True)
        return pool[0]

    def _search_via_ytdlp(self, game_title: str, max_results: int = 10) -> YouTubeVideoCandidate | None:
        import yt_dlp

        query = f"ytsearch{max_results}:{game_title} let's play gameplay"
        opts = {
            **self._base_ytdlp_opts(),
            "extract_flat": True,
            "skip_download": True,
        }
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(query, download=False)
            entries = (info or {}).get("entries") or []
            return self._pick_best_candidate(entries)
        except Exception as exc:
            logger.warning("yt-dlp search failed for '%s': %s", game_title, exc)
            return None

    def _search_via_api(self, game_title: str, max_results: int = 8) -> YouTubeVideoCandidate | None:
        try:
            with httpx.Client(timeout=20.0) as client:
                r = client.get(
                    "https://www.googleapis.com/youtube/v3/search",
                    params={
                        "part": "snippet",
                        "q": f"{game_title} let's play gameplay",
                        "type": "video",
                        "order": "viewCount",
                        "maxResults": max_results,
                        "key": settings.youtube_api_key,
                    },
                )
                r.raise_for_status()
                items = r.json().get("items") or []
                video_ids = [it["id"]["videoId"] for it in items if it.get("id", {}).get("videoId")]
                if not video_ids:
                    return None

                r2 = client.get(
                    "https://www.googleapis.com/youtube/v3/videos",
                    params={
                        "part": "snippet,statistics",
                        "id": ",".join(video_ids),
                        "key": settings.youtube_api_key,
                    },
                )
                r2.raise_for_status()
                entries = []
                for v in r2.json().get("items") or []:
                    snip = v.get("snippet") or {}
                    stats = v.get("statistics") or {}
                    entries.append(
                        {
                            "id": v.get("id"),
                            "title": snip.get("title"),
                            "channel": snip.get("channelTitle"),
                            "view_count": int(stats.get("viewCount") or 0),
                            "thumbnail": (snip.get("thumbnails") or {}).get("high", {}).get("url"),
                        }
                    )
                return self._pick_best_candidate(entries)
        except Exception as exc:
            logger.warning("YouTube Data API fallback failed for '%s': %s", game_title, exc)
            return None

    def _fetch_captions(self, video_id: str) -> str | None:
        """Try fetching YouTube subtitles/auto-captions (supports youtube-transcript-api v0.6 and v1.x)."""
        try:
            from youtube_transcript_api import YouTubeTranscriptApi
        except ImportError:
            return None

        preferred_langs = ["en", "ru", "en-US", "en-GB"]
        try:
            # v1.x API (instance-based)
            api = YouTubeTranscriptApi()
            if hasattr(api, "list"):
                transcript_list = api.list(video_id)
                transcript = None
                try:
                    transcript = transcript_list.find_transcript(preferred_langs)
                except Exception:
                    for t in transcript_list:
                        transcript = t
                        break
                if transcript:
                    fetched = transcript.fetch()
                    parts = [
                        (s.text if hasattr(s, "text") else s.get("text", "")).strip()
                        for s in fetched
                    ]
                    text = " ".join(p for p in parts if p)
                    return re.sub(r"\s+", " ", text).strip() or None
        except Exception as exc_v1:
            logger.debug("youtube-transcript-api v1 path failed for %s: %s", video_id, exc_v1)

        # Fallback for v0.6.x static API
        try:
            if hasattr(YouTubeTranscriptApi, "list_transcripts"):
                tlist = YouTubeTranscriptApi.list_transcripts(video_id)
                try:
                    t = tlist.find_transcript(preferred_langs)
                except Exception:
                    t = next(iter(tlist))
                fetched = t.fetch()
                text = " ".join(s.get("text", "").strip() for s in fetched if s.get("text"))
                return re.sub(r"\s+", " ", text).strip() or None
        except Exception as exc_v0:
            logger.debug("youtube-transcript-api v0 path failed for %s: %s", video_id, exc_v0)

        return None

    def _transcribe_via_groq_whisper(self, video_id: str) -> str | None:
        """Download up to max_audio_seconds (default 10 min) of audio and transcribe via Groq Whisper."""
        if not settings.groq_api_key:
            logger.info("Skipping Whisper fallback for %s: GROQ_API_KEY not configured", video_id)
            return None

        import yt_dlp
        from groq import Groq

        max_sec = settings.youtube_max_audio_seconds
        url = f"https://www.youtube.com/watch?v={video_id}"

        with tempfile.TemporaryDirectory(prefix="yt_audio_") as tmpdir:
            out_tmpl = str(Path(tmpdir) / "audio.%(ext)s")
            opts = {
                **self._base_ytdlp_opts(),
                "format": "worstaudio/bestaudio",
                "outtmpl": out_tmpl,
                "download_ranges": yt_dlp.utils.download_range_func(None, [(0, max_sec)]),
                "force_keyframes_at_cuts": False,
                "postprocessors": [
                    {
                        "key": "FFmpegExtractAudio",
                        "preferredcodec": "mp3",
                        "preferredquality": "64",
                    }
                ],
            }
            with yt_dlp.YoutubeDL(opts) as ydl:
                ydl.download([url])

            audio_files = list(Path(tmpdir).glob("audio.*"))
            if not audio_files:
                raise RuntimeError("yt-dlp did not produce an audio file")

            audio_path = audio_files[0]
            # Groq free Whisper file size cap is 25 MB
            if os.path.getsize(audio_path) > 24 * 1024 * 1024:
                raise RuntimeError("Audio excerpt exceeds 24MB Groq Whisper limit")

            client = Groq(api_key=settings.groq_api_key)
            with open(audio_path, "rb") as f:
                transcription = client.audio.transcriptions.create(
                    file=(audio_path.name, f.read()),
                    model=settings.groq_whisper_model,
                    response_format="text",
                )
            text = str(transcription).strip()
            return text or None

    def process_game_letsplay(
        self,
        game_title: str,
        *,
        llm_router=None,
        skip_llm: bool = False,
    ) -> YouTubeLetsPlayResult:
        """Fault-isolated pipeline: search -> captions/whisper -> LLM conclusion."""
        try:
            cand = self.search_popular_letsplay(game_title)
            if not cand:
                return YouTubeLetsPlayResult(
                    status="no_video",
                    error_message="No suitable YouTube let's play found",
                )

            transcript = self._fetch_captions(cand.video_id)
            source = "captions" if transcript else None

            if not transcript:
                try:
                    transcript = self._transcribe_via_groq_whisper(cand.video_id)
                    if transcript:
                        source = "whisper"
                except Exception as exc:
                    logger.warning("Groq Whisper fallback failed for %s: %s", cand.video_id, exc)

            if not transcript:
                return YouTubeLetsPlayResult(
                    video_id=cand.video_id,
                    title=cand.title,
                    channel_name=cand.channel_name,
                    view_count=cand.view_count,
                    duration_seconds=cand.duration_seconds,
                    video_url=cand.video_url,
                    thumbnail_url=cand.thumbnail_url,
                    transcript_source="none",
                    status="no_transcript",
                    error_message="Subtitles unavailable and Whisper fallback did not return text",
                )

            conclusion: str | None = None
            if not skip_llm and llm_router is not None:
                try:
                    conclusion, _ = llm_router.summarize_letsplay(
                        game_title=game_title,
                        video_title=cand.title,
                        channel_name=cand.channel_name,
                        transcript_text=transcript,
                    )
                except Exception as exc:
                    logger.warning("LLM conclusion failed for YouTube %s: %s", cand.video_id, exc)

            return YouTubeLetsPlayResult(
                video_id=cand.video_id,
                title=cand.title,
                channel_name=cand.channel_name,
                view_count=cand.view_count,
                duration_seconds=cand.duration_seconds,
                video_url=cand.video_url,
                thumbnail_url=cand.thumbnail_url,
                transcript_source=source,
                transcript_excerpt=transcript[:4000],
                ai_conclusion=conclusion,
                status="ok",
            )
        except Exception as exc:
            logger.exception("YouTube pipeline error for '%s'", game_title)
            return YouTubeLetsPlayResult(
                status="failed",
                error_message=str(exc)[:500],
            )


youtube_service = YouTubeService()
