from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.games import router as games_router
from app.api.monitor import router as monitor_router
from app.db.database import init_db_sync

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    try:
        init_db_sync()
        logger.info("Database schema initialized (pgvector enabled)")
    except Exception as exc:
        logger.warning("Database init skipped or failed at startup: %s", exc)
    yield


app = FastAPI(
    title="Metacritic AI",
    version="1.0.0",
    description="Metacritic Games & Reviews AI Analyzer with YouTube Let's Plays and Live Worker Monitoring",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(games_router)
app.include_router(monitor_router)


@app.get("/api/health", tags=["health"])
async def health() -> dict:
    return {"status": "ok"}
