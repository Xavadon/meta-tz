from __future__ import annotations

import logging
from functools import lru_cache

logger = logging.getLogger(__name__)

EMBEDDING_MODEL_NAME = "BAAI/bge-small-en-v1.5"


@lru_cache(maxsize=1)
def _get_embedder():
    from fastembed import TextEmbedding

    logger.info("Loading local fastembed model: %s", EMBEDDING_MODEL_NAME)
    return TextEmbedding(model_name=EMBEDDING_MODEL_NAME)


def build_game_embedding_text(
    *,
    title: str,
    genres: list[str] | None = None,
    developer: str | None = None,
    description: str | None = None,
    critic_summary: str | None = None,
    user_summary: str | None = None,
) -> str:
    parts = [f"Game: {title}"]
    if genres:
        parts.append(f"Genres: {', '.join(genres)}")
    if developer:
        parts.append(f"Developer: {developer}")
    if description:
        parts.append(f"Description: {description[:800]}")
    if critic_summary:
        parts.append(f"Critics: {critic_summary[:400]}")
    if user_summary:
        parts.append(f"Players: {user_summary[:400]}")
    return "\n".join(parts)


def compute_embedding(text: str) -> list[float]:
    embedder = _get_embedder()
    vectors = list(embedder.embed([text]))
    return [float(x) for x in vectors[0]]
