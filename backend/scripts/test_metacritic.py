"""Quick live smoke test: fetch 10 games from Metacritic and verify all required fields."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.metacritic_client import MetacriticClient


def main() -> None:
    with MetacriticClient(delay_min=0.4, delay_max=0.8) as client:
        print("=== 1. Fetching 'New Releases' block from /game/ ===")
        new_releases = client.get_new_releases(limit=20)
        print(f"Found {len(new_releases)} New Releases slugs: {new_releases[:5]} ...")

        print("\n=== 2. Fetching SEE ALL (New) page 1 ===")
        browse_slugs, total = client.get_browse_new(offset=0, limit=10)
        print(f"Total games in catalog: {total}, sample: {browse_slugs[:5]}")

        # Test 7 games from New Releases + 3 well-known multi-platform games with scores/trailers/reviews
        test_slugs = new_releases[:7] + [
            "elden-ring",
            "baldurs-gate-3",
            "hades-ii",
        ]

        print(f"\n=== 3. Parsing {len(test_slugs)} games in detail ===")
        results = []
        for i, slug in enumerate(test_slugs, 1):
            game = client.get_game_details(slug, include_reviews=True, max_reviews=10)
            if not game:
                print(f"[{i:02d}] {slug}: NOT FOUND")
                continue
            results.append(game.model_dump(mode="json"))

            plats_str = ", ".join(
                f"{p.name}(M:{p.metascore if p.metascore is not None else '-'}/U:{p.userscore if p.userscore is not None else '-'})"
                for p in game.platforms
            )
            print(
                f"[{i:02d}] {game.title} ({game.slug})\n"
                f"     Dev: {game.developer} | Release: {game.release_date} | Genres: {', '.join(game.genres)}\n"
                f"     Cover: {'OK' if game.cover_url else 'NONE'} | Trailer: {'OK' if game.trailer_url else 'NONE'} | Desc: {len(game.description or '')} chars\n"
                f"     Platforms ({len(game.platforms)}): {plats_str}\n"
                f"     Reviews: critic={len(game.critic_reviews)}/{game.total_critic_reviews}, user={len(game.user_reviews)}/{game.total_user_reviews}"
            )

        out_path = Path(__file__).resolve().parent / "sample_10_games.json"
        out_path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\nSaved full JSON dump to {out_path}")


if __name__ == "__main__":
    main()
