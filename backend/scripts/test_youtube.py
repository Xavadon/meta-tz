"""Quick local smoke test for YouTubeService: search popular let's play + fetch transcript."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.youtube_service import youtube_service


def main() -> None:
    test_games = ["Elden Ring", "Hades II", "Baldur's Gate 3"]
    for title in test_games:
        print(f"\n=== Testing YouTube for: {title} ===")
        res = youtube_service.process_game_letsplay(title, skip_llm=True)
        print(f"  Status:     {res.status}")
        print(f"  Video:      {res.title} ({res.video_url})")
        print(f"  Channel:    {res.channel_name} | Views: {res.view_count:,}" if res.view_count else f"  Channel:    {res.channel_name}")
        print(f"  Source:     {res.transcript_source}")
        if res.transcript_excerpt:
            print(f"  Excerpt:    {res.transcript_excerpt[:220]}...")
        if res.error_message:
            print(f"  Error:      {res.error_message}")


if __name__ == "__main__":
    main()
