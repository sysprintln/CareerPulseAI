import os
import time
from contextlib import asynccontextmanager
from typing import Any, Dict

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.orm import Session

from cache.redis_client import redis_cache
from config import settings
from db.models import get_db, init_db

# Ensure static asset directories exist before mounting StaticFiles
os.makedirs("assets/memes/templates", exist_ok=True)
os.makedirs("assets/memes/generated", exist_ok=True)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage application startup and shutdown lifecycle."""
    print("Starting up LinkedIn AI Influencer API...")
    init_db()
    yield
    print("Shutting down API and closing Redis connection pools...")
    await redis_cache.close()


app = FastAPI(
    title="LinkedIn AI Influencer Engine API",
    description="Backend orchestration system using LangGraph, pgvector, and Redis.",
    version="1.0.0",
    lifespan=lifespan,
)

# Allow local React dev server origins to call the API
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Serve generated memes and static templates directly in the browser
app.mount("/static/memes", StaticFiles(directory="assets/memes"), name="static_memes")


@app.get("/health", tags=["System Status"])
async def health_check() -> Dict[str, Any]:
    """Simple API liveness check."""
    return {"status": "healthy", "timestamp": time.time()}


@app.get("/api/v1/system/stats", tags=["System Status"])
async def system_stats_check(db: Session = Depends(get_db)) -> Dict[str, Any]:
    """
    Performs real-time health checks on PostgreSQL (including pgvector),
    verifies Redis cache speed, and checks LLM rate-limit token availability.
    """
    stats: Dict[str, Any] = {}

    # 1. Check PostgreSQL & pgvector health
    try:
        t_start = time.perf_counter()
        db.execute(text("SELECT 1;"))
        ext_row = db.execute(
            text("SELECT extname FROM pg_extension WHERE extname = 'vector';")
        ).fetchone()
        stats["database"] = {
            "status": "connected",
            "latency_ms": round((time.perf_counter() - t_start) * 1000, 2),
            "pgvector": "active" if ext_row else "missing",
        }
    except Exception as e:
        stats["database"] = {"status": "disconnected", "error": str(e)}

    # 2. Check Redis latency
    try:
        t_start = time.perf_counter()
        await redis_cache.client.ping()
        stats["redis_cache"] = {
            "status": "connected",
            "latency_ms": round((time.perf_counter() - t_start) * 1000, 2),
        }
    except Exception as e:
        stats["redis_cache"] = {"status": "disconnected", "error": str(e)}

    # 3. Check LLM rate-limiter token bucket status
    try:
        groq_tokens = await redis_cache.client.hget("ratelimit:bucket:groq", "tokens")
        gemini_tokens = await redis_cache.client.hget("ratelimit:bucket:gemini", "tokens")
        stats["rate_limits"] = {
            "groq_tokens_remaining": (
                float(groq_tokens) if groq_tokens is not None else float(settings.GROQ_RPM_LIMIT)
            ),
            "gemini_tokens_remaining": (
                float(gemini_tokens) if gemini_tokens is not None else float(settings.GEMINI_RPM_LIMIT)
            ),
        }
    except Exception as e:
        stats["rate_limits"] = {"error": str(e)}

    if any(
        service.get("status") == "disconnected"
        for service in [stats.get("database", {}), stats.get("redis_cache", {})]
    ):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"message": "System services unavailable", "stats": stats},
        )

    return stats