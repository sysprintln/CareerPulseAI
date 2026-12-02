import os
import time
from contextlib import asynccontextmanager
from typing import Any, Dict
from urllib.parse import quote

import httpx
from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.orm import Session

from cache.redis_client import redis_cache
from config import settings
from db.models import get_db, init_db
from mcp_servers.jobs_mcp import fetch_ai_jobs
from mcp_servers.linkedin_mcp import save_linkedin_credentials
from mcp_servers.news_mcp import fetch_latest_ai_news
from mcp_servers.scams_mcp import fetch_ai_scams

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
                float(groq_tokens)
                if groq_tokens is not None
                else float(settings.GROQ_RPM_LIMIT)
            ),
            "gemini_tokens_remaining": (
                float(gemini_tokens)
                if gemini_tokens is not None
                else float(settings.GEMINI_RPM_LIMIT)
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


@app.get("/auth/linkedin/login", tags=["LinkedIn OAuth2"])
async def linkedin_login():
    scope = quote("openid profile email w_member_social")
    redirect_uri = quote(settings.LINKEDIN_REDIRECT_URI, safe="")
    auth_url = (
        f"https://www.linkedin.com/oauth/v2/authorization"
        f"?response_type=code"
        f"&client_id={settings.LINKEDIN_CLIENT_ID}"
        f"&redirect_uri={redirect_uri}"
        f"&scope={scope}"
    )
    return RedirectResponse(auth_url)


@app.get("/auth/linkedin/callback", tags=["LinkedIn OAuth2"])
async def linkedin_callback(code: str):
    async with httpx.AsyncClient(timeout=15.0) as client:
        # 1. Trade authorization code for access token
        token_resp = await client.post(
            "https://www.linkedin.com/oauth/v2/accessToken",
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": settings.LINKEDIN_REDIRECT_URI,
                "client_id": settings.LINKEDIN_CLIENT_ID,
                "client_secret": settings.LINKEDIN_CLIENT_SECRET,
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        token_resp.raise_for_status()
        token_data = token_resp.json()
        access_token = token_data["access_token"]

        # 2. Get UserInfo details to map target author_urn
        info_resp = await client.get(
            "https://api.linkedin.com/v2/userinfo",
            headers={"Authorization": f"Bearer {access_token}"},
        )
        info_resp.raise_for_status()
        sub = info_resp.json()["sub"]
        author_urn = f"urn:li:person:{sub}"

        await save_linkedin_credentials(
            access_token, author_urn, token_data.get("expires_in", 5184000)
        )
        return {"message": "Success! LinkedIn token saved.", "author_urn": author_urn}


@app.get(
    "/api/v1/mcp/preview/{category}",
    tags=["MCP Scrapers"],
    responses={
        status.HTTP_400_BAD_REQUEST: {
            "description": "Invalid scraper category provided.",
        }
    },
)
async def preview_scraper(category: str, force_refresh: bool = False):
    if category == "ai_news":
        items = await fetch_latest_ai_news(force_refresh=force_refresh)
    elif category == "ai_jobs":
        items = await fetch_ai_jobs(force_refresh=force_refresh)
    elif category == "ai_scam":
        items = await fetch_ai_scams(force_refresh=force_refresh)
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid Category",
        )
    return {"category": category, "count": len(items), "items": items}