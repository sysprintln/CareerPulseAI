import asyncio
import logging
import os
import re
import secrets
import time
import uuid
from datetime import datetime, timedelta, timezone
from contextlib import asynccontextmanager
from typing import Any, Literal
from urllib.parse import quote, urlencode, urlparse

import httpx
from fastapi import Depends, FastAPI, File, HTTPException, Query, Request, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from langgraph.types import Command
from pydantic import BaseModel, Field
from sqlalchemy import func, text
from sqlalchemy.orm import Session

from logging_config import configure_library_warning_filters, configure_logging

configure_logging()
configure_library_warning_filters()

from agents.graph import get_compiled_graph
from cache.redis_client import redis_cache
from config import ENV_PATH, settings
from db.models import ContentCategory, MemeTemplate, Post, PostStatus, SessionLocal, get_db, init_db
from mcp_servers.base_utils import normalize_source_url
from mcp_servers.jobs_mcp import fetch_ai_jobs
from mcp_servers.linkedin_mcp import get_linkedin_credentials, save_linkedin_credentials
from mcp_servers.news_mcp import fetch_latest_ai_news, search_topic_news
from mcp_servers.scams_mcp import fetch_ai_scams
from services.meme_editor import revise_meme_captions

logger = logging.getLogger(__name__)

# Ensure static asset directories exist before mounting StaticFiles
os.makedirs("assets/memes/templates", exist_ok=True)
os.makedirs("assets/memes/generated", exist_ok=True)
os.makedirs("assets/memes/uploads", exist_ok=True)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage application startup and shutdown lifecycle."""
    logger.info("Starting LinkedIn AI Influencer API")
    try:
        init_db()
        logger.info("Database initialization completed")
        yield
    except Exception:
        logger.exception("Application lifecycle failed")
        raise
    finally:
        logger.info("Shutting down API and closing Redis connection pools")
        try:
            await redis_cache.close()
        except Exception:
            logger.exception("Failed to close Redis connection pools")


app = FastAPI(
    title="LinkedIn AI Influencer Engine API",
    description="Backend orchestration system using LangGraph, pgvector, and Redis.",
    version="1.0.0",
    lifespan=lifespan,
)

# Serve generated memes and static templates directly in the browser
GENERATED_MEMES_DIR = os.path.realpath(os.path.join("assets", "memes", "generated"))


@app.get("/static/memes/generated/{filename}", include_in_schema=False)
async def get_generated_meme(filename: str):
    if not re.fullmatch(r"(?:meme_[A-Za-z0-9_]+|rev_[A-Za-z0-9]+)\.png", filename):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Meme not found.")

    file_path = os.path.join(GENERATED_MEMES_DIR, filename)
    if not os.path.isfile(file_path):
        expected_url = f"/static/memes/generated/{filename}"
        drafts = await redis_cache.get_all_pending_threads()
        draft = next((item for item in drafts if item.get("meme_web_url") == expected_url), None)
        if draft is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Meme not found.")

        try:
            await asyncio.to_thread(
                revise_meme_captions,
                template_id=draft.get("meme_template_id") or "two_buttons",
                new_top_text=draft.get("meme_top_text") or "",
                new_bottom_text=draft.get("meme_bottom_text") or "",
                output_path=file_path,
            )
        except Exception as exc:
            logger.exception("Failed to recreate missing generated meme | filename=%s", filename)
            raise HTTPException(status_code=500, detail="Unable to recreate meme.") from exc

    if not os.path.isfile(file_path):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Meme not found.")
    return FileResponse(file_path, media_type="image/png")


app.mount("/static/memes", StaticFiles(directory="assets/memes"), name="static_memes")

GOOGLE_SESSION_COOKIE = "ai_pulse_session"
GOOGLE_STATE_COOKIE = "google_oauth_state"
GOOGLE_SESSION_TTL_SECONDS = 8 * 60 * 60


@app.middleware("http")
async def log_api_requests(request: Request, call_next):
    """Log API request outcomes without recording query strings or credentials."""
    request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex
    request.state.request_id = request_id
    started_at = time.perf_counter()

    try:
        response = await call_next(request)
    except Exception:
        elapsed_ms = round((time.perf_counter() - started_at) * 1000, 2)
        logger.exception(
            "API request failed | request_id=%s method=%s path=%s duration_ms=%s",
            request_id,
            request.method,
            request.url.path,
            elapsed_ms,
        )
        raise

    elapsed_ms = round((time.perf_counter() - started_at) * 1000, 2)
    log_method = logger.warning if response.status_code >= 500 else logger.info
    log_method(
        "API request completed | request_id=%s method=%s path=%s status_code=%s duration_ms=%s",
        request_id,
        request.method,
        request.url.path,
        response.status_code,
        elapsed_ms,
    )
    response.headers["X-Request-ID"] = request_id
    return response


@app.middleware("http")
async def require_google_session(request: Request, call_next):
    """Require a server-side Google session for all routes except login and liveness."""
    public_paths = {
        "/health",
        "/auth/google/login",
        "/auth/google/callback",
        "/auth/google/session",
    }
    if request.method == "OPTIONS" or request.url.path in public_paths:
        return await call_next(request)

    session_id = request.cookies.get(GOOGLE_SESSION_COOKIE, "")
    if not session_id:
        return JSONResponse({"detail": "Authentication required"}, status_code=401)

    try:
        email = await redis_cache.get_fast_cache(f"auth:google:session:{session_id}")
    except Exception:
        logger.exception("Google session lookup failed")
        return JSONResponse({"detail": "Authentication service unavailable"}, status_code=503)
    if not email:
        response = JSONResponse({"detail": "Authentication required"}, status_code=401)
        response.delete_cookie(GOOGLE_SESSION_COOKIE, path="/")
        return response

    request.state.user_email = email
    return await call_next(request)


# ------------------------------------------------------------------
# Request Schemas
# ------------------------------------------------------------------
PostCategoryLiteral = Literal["ai_news", "ai_jobs", "ai_scam", "tech_meme"]


class TriggerRequest(BaseModel):
    category: PostCategoryLiteral = "ai_news"
    topic: str | None = Field(default=None, max_length=160)


class FeedbackRequest(BaseModel):
    feedback: str = Field(..., min_length=1, description="Revision instructions for the draft or meme.")


class RedditSetupRequest(BaseModel):
    endpoint: str = Field(..., min_length=1, max_length=2048)
    managed_token: str = Field(..., min_length=16, max_length=4096)
    subreddit: str = Field(..., min_length=2, max_length=21)


class AutoPilotRequest(BaseModel):
    enabled: bool

class ApproveRequest(BaseModel):
    manual_text: str | None = Field(default=None, description="Optional manual text override before publishing.")
    include_image: bool = True
    publish_linkedin: bool = True
    publish_reddit: bool = False


class MemeTemplateCoordinateSave(BaseModel):
    id: str
    name: str
    file_path: str
    box_coordinates_json: list[dict[str, int | str]]


# ------------------------------------------------------------------
# Google OAuth Login
# ------------------------------------------------------------------
def _google_allowed_emails() -> set[str]:
    return {
        email.strip().lower()
        for email in settings.GOOGLE_ALLOWED_EMAILS.split(",")
        if email.strip()
    }


@app.get("/auth/google/login", tags=["Google OAuth2"])
async def google_login():
    if not settings.GOOGLE_CLIENT_ID or not settings.GOOGLE_CLIENT_SECRET:
        raise HTTPException(status_code=503, detail="Google OAuth is not configured")
    state = secrets.token_urlsafe(32)
    params = urlencode(
        {
            "client_id": settings.GOOGLE_CLIENT_ID,
            "redirect_uri": settings.GOOGLE_REDIRECT_URI,
            "response_type": "code",
            "scope": "openid email profile",
            "state": state,
            "prompt": "select_account",
        }
    )
    response = RedirectResponse(f"https://accounts.google.com/o/oauth2/v2/auth?{params}")
    response.set_cookie(
        GOOGLE_STATE_COOKIE,
        state,
        httponly=True,
        secure=settings.AUTH_COOKIE_SECURE,
        samesite="lax",
        max_age=600,
        path="/auth/google",
    )
    return response


@app.get("/auth/google/callback", tags=["Google OAuth2"])
async def google_callback(request: Request, code: str, state: str):
    expected_state = request.cookies.get(GOOGLE_STATE_COOKIE, "")
    if not expected_state or not secrets.compare_digest(expected_state, state):
        raise HTTPException(status_code=400, detail="Invalid OAuth state")
    allowed_emails = _google_allowed_emails()
    if not allowed_emails:
        raise HTTPException(status_code=403, detail="No Google accounts are allowed")

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            token_response = await client.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "code": code,
                    "client_id": settings.GOOGLE_CLIENT_ID,
                    "client_secret": settings.GOOGLE_CLIENT_SECRET,
                    "redirect_uri": settings.GOOGLE_REDIRECT_URI,
                    "grant_type": "authorization_code",
                },
            )
            token_response.raise_for_status()
            access_token = token_response.json()["access_token"]
            user_response = await client.get(
                "https://openidconnect.googleapis.com/v1/userinfo",
                headers={"Authorization": f"Bearer {access_token}"},
            )
            user_response.raise_for_status()
            user = user_response.json()
        email = str(user.get("email", "")).strip().lower()
        if not user.get("email_verified") or email not in allowed_emails:
            raise HTTPException(status_code=403, detail="This Google account is not authorized")
        session_id = secrets.token_urlsafe(48)
        await redis_cache.set_fast_cache(
            f"auth:google:session:{session_id}",
            email,
            ttl_seconds=GOOGLE_SESSION_TTL_SECONDS,
        )
        response = RedirectResponse(
            f"{settings.FRONTEND_URL.rstrip('/')}/?login=success",
            status_code=status.HTTP_303_SEE_OTHER,
        )
        response.set_cookie(
            GOOGLE_SESSION_COOKIE,
            session_id,
            httponly=True,
            secure=settings.AUTH_COOKIE_SECURE,
            samesite="none" if settings.AUTH_COOKIE_SECURE else "lax",
            max_age=GOOGLE_SESSION_TTL_SECONDS,
            path="/",
        )
        response.delete_cookie(GOOGLE_STATE_COOKIE, path="/auth/google")
        return response
    except HTTPException:
        raise
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        logger.exception("Google OAuth callback failed")
        raise HTTPException(status_code=502, detail="Google sign-in failed") from exc


@app.get("/auth/google/session", tags=["Google OAuth2"])
async def google_session_status(request: Request) -> dict[str, Any]:
    session_id = request.cookies.get(GOOGLE_SESSION_COOKIE, "")
    if not session_id:
        return {"authenticated": False}
    try:
        email = await redis_cache.get_fast_cache(f"auth:google:session:{session_id}")
    except Exception:
        logger.exception("Google session lookup failed")
        raise HTTPException(status_code=503, detail="Authentication service unavailable")
    return {"authenticated": bool(email), "email": email if email else None}


@app.post("/auth/google/logout", tags=["Google OAuth2"])
async def google_logout(request: Request):
    session_id = request.cookies.get(GOOGLE_SESSION_COOKIE, "")
    if session_id:
        await redis_cache.delete_cache(f"auth:google:session:{session_id}")
    response = JSONResponse({"authenticated": False})
    response.delete_cookie(GOOGLE_SESSION_COOKIE, path="/")
    return response


# ------------------------------------------------------------------
# System Status Endpoints
# ------------------------------------------------------------------
@app.get("/health", tags=["System Status"])
async def health_check() -> dict[str, Any]:
    """Simple API liveness check."""
    return {"status": "healthy", "timestamp": time.time()}


@app.get("/api/v1/system/stats", tags=["System Status"])
async def system_stats_check(db: Session = Depends(get_db)) -> dict[str, Any]:
    """
    Performs real-time health checks on PostgreSQL (including pgvector),
    verifies Redis cache speed, and checks LLM rate-limit token availability.
    """
    stats: dict[str, Any] = {}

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
        logger.exception("PostgreSQL health check failed")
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
        logger.exception("Redis health check failed")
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
        logger.exception("Rate-limit health check failed")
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


# ------------------------------------------------------------------
# LinkedIn OAuth2 Endpoints
# ------------------------------------------------------------------
@app.get("/auth/linkedin/status", tags=["LinkedIn OAuth2"])
async def linkedin_status() -> dict[str, bool]:
    """Report whether publishing credentials are configured without exposing them."""
    try:
        credentials = await get_linkedin_credentials()
    except Exception:
        logger.exception("Unable to check LinkedIn credential status")
        credentials = {}
    return {
        "connected": bool(
            (credentials.get("access_token") or "").strip()
            and (credentials.get("author_urn") or "").strip()
        )
    }


@app.get("/auth/linkedin/login", tags=["LinkedIn OAuth2"])
async def linkedin_login():
    scope = quote("openid profile email w_member_social w_organization_social r_organization_admin")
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
    logger.info("Processing LinkedIn OAuth callback")
    try:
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
            profile_author_urn = f"urn:li:person:{sub}"
            author_urn = settings.LINKEDIN_AUTHOR_URN.strip() or profile_author_urn

            await save_linkedin_credentials(
                access_token, author_urn, token_data.get("expires_in", 5184000)
            )
            logger.info("LinkedIn OAuth credentials saved | author_urn=%s", author_urn)
            return RedirectResponse(
                url=f"{settings.FRONTEND_URL.rstrip('/')}/?linkedin=connected",
                status_code=status.HTTP_303_SEE_OTHER,
            )
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        logger.exception("LinkedIn OAuth callback failed: %s", exc)
        raise HTTPException(status_code=502, detail="LinkedIn OAuth exchange failed") from exc


# ------------------------------------------------------------------
# MCP Scraper Preview Endpoints
# ------------------------------------------------------------------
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


# ------------------------------------------------------------------
# LangGraph HITL Workflow Endpoints
# ------------------------------------------------------------------
@app.get("/api/trending", tags=["Trending"])
async def get_trending_news(
    topic: str = Query(default="", max_length=160),
    limit: int = Query(default=12, ge=1, le=30),
    timeframe: str = Query(default="24h", pattern="^(3h|6h|12h|24h)$"),
    refresh: bool = Query(default=False),
):
    query = topic.strip()
    if query:
        items = await search_topic_news(
            query, max_items=limit, timeframe=timeframe, force_refresh=refresh
        )
    else:
        items = await search_topic_news(
            "technology OR cryptocurrency OR artificial intelligence OR startup",
            max_items=limit,
            timeframe=timeframe,
            force_refresh=refresh,
        )
    return {"topic": query, "timeframe": timeframe, "items": items, "count": len(items)}

def _trending_topic_usage_sync() -> list[dict[str, str]]:
    with SessionLocal() as db:
        rows = (
            db.query(Post.source_url, Post.category)
            .filter(
                Post.source_url.is_not(None),
                Post.category.in_([ContentCategory.AI_NEWS, ContentCategory.TECH_MEME]),
            )
            .all()
        )
    return [
        {"source_url": normalize_source_url(source_url), "category": category.value if hasattr(category, "value") else str(category)}
        for source_url, category in rows
        if source_url
    ]


@app.get("/api/trending/usage", tags=["Trending"])
async def get_trending_topic_usage():
    return {"items": await asyncio.to_thread(_trending_topic_usage_sync)}


@app.get("/api/settings/auto-pilot", tags=["Settings"])
async def get_auto_pilot_setting() -> dict[str, bool]:
    return {"enabled": await redis_cache.get_auto_pilot_enabled()}


@app.put("/api/settings/auto-pilot", tags=["Settings"])
async def update_auto_pilot_setting(req: AutoPilotRequest) -> dict[str, bool]:
    await redis_cache.set_auto_pilot_enabled(req.enabled)
    logger.warning("Auto-pilot setting changed | enabled=%s", req.enabled)
    return {"enabled": req.enabled}

@app.post("/api/workflows/trigger", tags=["LangGraph HITL Workflows"])
async def trigger_new_draft(req: TriggerRequest):
    """Starts a new LangGraph draft pipeline and pauses at human_review_node."""
    thread_id = f"{req.category}_{uuid.uuid4().hex[:8]}"
    graph = await get_compiled_graph()
    config = {"configurable": {"thread_id": thread_id}}

    initial_state = {
        "thread_id": thread_id,
        "category": req.category,
        "topic": req.topic.strip() if req.topic else None,
        "revision_count": 0,
        "status": "drafting",
        "auto_approve": await redis_cache.get_auto_pilot_enabled(),
        "publish_linkedin": True,
        "publish_reddit": False,
    }

    try:
        final_state = await graph.ainvoke(initial_state, config=config)
        pending = await redis_cache.get_fast_cache(f"thread:pending:{thread_id}")
    except ValueError as exc:
        if str(exc).startswith("No fresh source available for category"):
            logger.info("No fresh source available | category=%s | %s", req.category, exc)
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        logger.exception(
            "Draft workflow failed due to invalid configuration | thread_id=%s",
            thread_id,
        )
        raise HTTPException(status_code=503, detail="Unable to create draft") from exc
    except Exception as exc:
        logger.exception("Draft workflow failed | thread_id=%s", thread_id)
        raise HTTPException(status_code=503, detail="Unable to create draft") from exc

    workflow_status = final_state.get("status", "pending_review")
    return {
        "message": (
            "Workflow auto-published to LinkedIn"
            if workflow_status == "published"
            else "Draft created and paused for human review"
        ),
        "thread_id": thread_id,
        "status": workflow_status,
        "draft": pending,
    }


def _list_published_posts_sync(platform: str, page: int, page_size: int) -> dict[str, Any]:
    with SessionLocal() as db:
        query = db.query(Post).filter(Post.status == PostStatus.PUBLISHED)
        if platform == "linkedin":
            query = query.filter(Post.published_linkedin.is_(True))
        elif platform == "reddit":
            query = query.filter(Post.published_reddit.is_(True))
        total = query.count()
        records = (
            query.order_by(Post.updated_at.desc(), Post.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
            .all()
        )
        items = []
        for post in records:
            platforms = []
            if post.published_linkedin:
                platforms.append("linkedin")
            if post.published_reddit:
                platforms.append("reddit")
            items.append({
                "thread_id": post.thread_id,
                "category": post.category.value if hasattr(post.category, "value") else str(post.category),
                "draft_text": post.draft_text,
                "source_url": post.source_url,
                "linkedin_urn": post.linkedin_urn,
                "reddit_url": post.reddit_url,
                "platforms": platforms,
                "published_at": (post.updated_at or post.created_at).isoformat(),
            })
        return {"items": items, "total": total, "page": page, "page_size": page_size, "pages": (total + page_size - 1) // page_size}


def _aggregate_published_analytics(rows: list[Any]) -> dict[str, Any]:
    """Convert grouped database rows into chronological daily/category totals."""
    by_date: dict[str, dict[str, int]] = {}
    for row in rows:
        raw_date, raw_category, count = row
        date_key = raw_date.isoformat() if hasattr(raw_date, "isoformat") else str(raw_date)
        category = raw_category.value if hasattr(raw_category, "value") else str(raw_category)
        by_date.setdefault(date_key, {})[category] = int(count)

    categories = [category.value for category in ContentCategory]
    dates = [
        {
            "date": date_key,
            "total": sum(category_counts.values()),
            "categories": {category: category_counts.get(category, 0) for category in categories},
        }
        for date_key, category_counts in sorted(by_date.items())
    ]
    totals = {
        category: sum(item["categories"][category] for item in dates)
        for category in categories
    }
    return {"dates": dates, "totals": totals, "total": sum(totals.values())}


def _published_analytics_sync(days: int) -> dict[str, Any]:
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    with SessionLocal() as db:
        rows = (
            db.query(func.date(Post.updated_at), Post.category, func.count(Post.id))
            .filter(Post.status == PostStatus.PUBLISHED, Post.updated_at >= cutoff)
            .group_by(func.date(Post.updated_at), Post.category)
            .order_by(func.date(Post.updated_at))
            .all()
        )
    return _aggregate_published_analytics(rows)


@app.get("/api/posts/analytics", tags=["Published Posts"])
async def published_post_analytics(days: int = Query(default=30, ge=1, le=365)):
    analytics = await asyncio.to_thread(_published_analytics_sync, days)
    return {"days": days, **analytics}


@app.get("/api/posts/published", tags=["Published Posts"])
async def list_published_posts(
    platform: Literal["all", "linkedin", "reddit"] = "all",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=100),
):
    return await asyncio.to_thread(_list_published_posts_sync, platform, page, page_size)

@app.get("/api/workflows/pending", tags=["LangGraph HITL Workflows"])
async def list_pending_drafts():
    """Fetches all paused drafts directly from Redis in <10ms."""
    t0 = time.perf_counter()
    drafts = await redis_cache.get_all_pending_threads()
    drafts.sort(
        key=lambda draft: draft.get("published_at") or draft.get("created_at") or "",
        reverse=True,
    )
    elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)

    return {
        "count": len(drafts),
        "redis_latency_ms": elapsed_ms,
        "drafts": drafts,
    }


@app.post("/api/workflows/{thread_id}/feedback", tags=["LangGraph HITL Workflows"])
async def submit_human_feedback(thread_id: str, req: FeedbackRequest):
    """Resumes a paused LangGraph thread with revision instructions and loops back to review."""
    existing = await redis_cache.get_fast_cache(f"thread:pending:{thread_id}")
    if not existing:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No pending draft found for thread_id '{thread_id}'.",
        )

    graph = await get_compiled_graph()
    config = {"configurable": {"thread_id": thread_id}}

    try:
        await graph.ainvoke(
            Command(resume={"action": "revise", "feedback": req.feedback}),
            config=config,
        )
        updated = await redis_cache.get_fast_cache(f"thread:pending:{thread_id}")
    except Exception as exc:
        logger.exception("Draft revision failed | thread_id=%s", thread_id)
        raise HTTPException(status_code=503, detail="Unable to revise draft") from exc

    return {
        "message": "Draft revised!",
        "draft": updated,
    }


@app.post("/api/workflows/{thread_id}/media", tags=["LangGraph HITL Workflows"])
async def upload_draft_media(thread_id: str, file: UploadFile = File(...)):
    """Upload a replacement image or MP4 video for a pending draft."""
    pending_key = f"thread:pending:{thread_id}"
    pending = await redis_cache.get_fast_cache(pending_key)
    if not pending:
        raise HTTPException(status_code=404, detail="No pending draft found.")

    extension = os.path.splitext(file.filename or "")[1].lower()
    if extension in {".jpg", ".jpeg", ".png", ".gif"} and (file.content_type or "").startswith("image/"):
        media_type = "image"
    elif extension == ".mp4" and file.content_type in {"video/mp4", "application/mp4"}:
        media_type = "video"
    else:
        raise HTTPException(status_code=415, detail="Upload a JPG, PNG, GIF, or MP4 file.")

    media_dir = os.path.realpath(os.path.join("assets", "memes", "uploads"))
    os.makedirs(media_dir, exist_ok=True)
    filename = f"{thread_id}_{uuid.uuid4().hex}{extension}"
    media_path = os.path.join(media_dir, filename)
    total_bytes = 0
    try:
        with open(media_path, "wb") as destination:
            while chunk := await file.read(1024 * 1024):
                total_bytes += len(chunk)
                if total_bytes > 200 * 1024 * 1024:
                    raise HTTPException(status_code=413, detail="Media upload exceeds 200 MB.")
                destination.write(chunk)
    except Exception:
        if os.path.exists(media_path):
            os.remove(media_path)
        raise
    finally:
        await file.close()

    old_path = pending.get("upload_media_path")
    if old_path:
        old_realpath = os.path.realpath(old_path)
        if os.path.commonpath([media_dir, old_realpath]) == media_dir and os.path.isfile(old_realpath):
            os.remove(old_realpath)

    media_url = f"/static/memes/uploads/{filename}"
    pending.update({
        "upload_media_path": media_path,
        "upload_media_type": media_type,
        "upload_media_url": media_url,
    })
    await redis_cache.cache_pending_thread(thread_id, pending)
    return {"media_path": media_path, "media_type": media_type, "media_url": media_url}

@app.delete("/api/workflows/{thread_id}/media", tags=["LangGraph HITL Workflows"])
async def clear_draft_media(thread_id: str):
    """Remove the current replacement upload from a pending draft."""
    pending_key = f"thread:pending:{thread_id}"
    pending = await redis_cache.get_fast_cache(pending_key)
    if not pending:
        raise HTTPException(status_code=404, detail="No pending draft found.")
    media_dir = os.path.realpath(os.path.join("assets", "memes", "uploads"))
    media_path = pending.get("upload_media_path")
    if media_path:
        target_path = os.path.realpath(media_path)
        if os.path.commonpath([media_dir, target_path]) == media_dir and os.path.isfile(target_path):
            os.remove(target_path)
    pending.pop("upload_media_path", None)
    pending.pop("upload_media_type", None)
    pending.pop("upload_media_url", None)
    await redis_cache.cache_pending_thread(thread_id, pending)
    return {"message": "Replacement media removed."}

def _update_env_values(path: str, values: dict[str, str]) -> None:
    env_path = os.path.realpath(path)
    existing_lines: list[str] = []
    if os.path.isfile(env_path):
        with open(env_path, "r", encoding="utf-8") as source:
            existing_lines = source.read().splitlines()
    pending = dict(values)
    result: list[str] = []
    for line in existing_lines:
        key, separator, _value = line.partition("=")
        if separator and key in pending:
            result.append(f"{key}={pending.pop(key)}")
        else:
            result.append(line)
    result.extend(f"{key}={value}" for key, value in pending.items())
    contents = "\n".join(result) + "\n"
    temporary = f"{env_path}.{uuid.uuid4().hex}.tmp"
    try:
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as destination:
            destination.write(contents)
            destination.flush()
            os.fsync(destination.fileno())
        if os.path.exists(env_path):
            with open(temporary, "r", encoding="utf-8") as source:
                updated_contents = source.read()
            with open(env_path, "w", encoding="utf-8", newline="\n") as destination:
                destination.write(updated_contents)
                destination.flush()
                os.fsync(destination.fileno())
            os.chmod(env_path, 0o600)
        else:
            os.rename(temporary, env_path)
            os.chmod(env_path, 0o600)
    finally:
        if os.path.exists(temporary):
            os.remove(temporary)

@app.post("/auth/reddit/configure", tags=["Reddit Publishing"])
async def configure_reddit(request: RedditSetupRequest) -> dict[str, Any]:
    endpoint = request.endpoint.strip()
    parsed = urlparse(endpoint)
    subreddit = request.subreddit.strip().removeprefix("r/")
    managed_token = request.managed_token.strip()
    if not managed_token.startswith("devvit_at_"):
        raise HTTPException(status_code=400, detail="Managed token must be a Devvit app token starting with devvit_at_.")
    if parsed.scheme != "https" or not parsed.hostname or not parsed.hostname.endswith("-external.devvit.net"):
        raise HTTPException(status_code=400, detail="Enter the HTTPS Devvit external endpoint URL.")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise HTTPException(status_code=400, detail="Endpoint URL must not include credentials, query parameters, or fragments.")
    if not re.fullmatch(r"[A-Za-z0-9_]{2,21}", subreddit):
        raise HTTPException(status_code=400, detail="Enter a valid subreddit name without r/.")

    values = {
        "DEVVIT_REDDIT_ENDPOINT": endpoint,
        "DEVVIT_REDDIT_MANAGED_TOKEN": managed_token,
        "REDDIT_SUBREDDIT": subreddit,
    }
    try:
        await asyncio.to_thread(_update_env_values, str(ENV_PATH), values)
    except OSError as exc:
        logger.exception("Failed writing Reddit integration settings")
        raise HTTPException(status_code=500, detail="Could not write Reddit settings to .env.") from exc

    for key, value in values.items():
        os.environ[key] = value
        setattr(settings, key, value)
    return {"configured": True, "subreddit": subreddit}

@app.get("/auth/reddit/status", tags=["Reddit Publishing"])
async def reddit_status() -> dict[str, Any]:
    configured = all((
        settings.DEVVIT_REDDIT_ENDPOINT,
        settings.DEVVIT_REDDIT_MANAGED_TOKEN,
        settings.REDDIT_SUBREDDIT,
    ))
    return {"configured": bool(configured), "subreddit": settings.REDDIT_SUBREDDIT or None}


@app.post("/api/workflows/{thread_id}/approve", tags=["LangGraph HITL Workflows"])
async def approve_and_publish(thread_id: str, req: ApproveRequest):
    """Resumes a paused LangGraph thread with 'approve' and publishes to LinkedIn."""
    existing = await redis_cache.get_fast_cache(f"thread:pending:{thread_id}")
    if not existing:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No pending draft found for thread_id '{thread_id}'.",
        )

    if not req.publish_linkedin and not req.publish_reddit:
        raise HTTPException(status_code=400, detail="Select at least one publishing platform.")

    graph = await get_compiled_graph()
    config = {"configurable": {"thread_id": thread_id}}

    # Resume the workflow with approve action
    resume_payload = {
        "action": "approve",
        "manual_text": req.manual_text,
        "include_image": req.include_image,
        "media_path": existing.get("upload_media_path"),
        "media_type": existing.get("upload_media_type"),
        "publish_linkedin": req.publish_linkedin,
        "publish_reddit": req.publish_reddit,
    }

    try:
        final_state = await graph.ainvoke(
            Command(resume=resume_payload),
            config=config,
        )
    except Exception as exc:
        logger.exception("Draft approval/publication failed | thread_id=%s", thread_id)
        raise HTTPException(status_code=503, detail="Unable to publish draft") from exc

    return {
        "message": "🚀 Published to LinkedIn!",
        "linkedin_urn": final_state.get("linkedin_urn"),
        "reddit_url": final_state.get("reddit_url"),
        "platform_results": final_state.get("platform_results", {}),
        "platform_errors": final_state.get("platform_errors", {}),
        "status": final_state.get("status"),
    }


def _delete_draft_row_sync(db: Session, thread_id: str) -> None:
    db.execute(
        text("DELETE FROM posts WHERE thread_id = :tid"),
        {"tid": thread_id},
    )
    db.commit()


@app.delete("/api/workflows/{thread_id}", tags=["LangGraph HITL Workflows"])
async def delete_pending_draft(
    thread_id: str,
    db: Session = Depends(get_db),
):
    """Deletes a pending draft from Redis and removes any matching post row from PostgreSQL."""
    existing = await redis_cache.get_fast_cache(f"thread:pending:{thread_id}")
    if not existing:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No pending draft found for thread_id '{thread_id}'.",
        )

    try:
        await redis_cache.evict_pending_thread(thread_id)
        await asyncio.to_thread(_delete_draft_row_sync, db, thread_id)
    except Exception as exc:
        logger.exception("Failed to delete draft | thread_id=%s", thread_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to delete draft",
        ) from exc

    return {"message": f"Draft {thread_id} deleted successfully"}


# ------------------------------------------------------------------
# Visual Meme Coordinate Editor Endpoints
# ------------------------------------------------------------------
def _save_meme_template_sync(db: Session, tpl: MemeTemplateCoordinateSave) -> None:
    record = MemeTemplate(
        id=tpl.id,
        name=tpl.name,
        file_path=tpl.file_path,
        box_coordinates_json=tpl.box_coordinates_json,
    )
    db.merge(record)
    db.commit()


@app.post("/api/memes/templates", tags=["Visual Meme Coordinate Editor"])
async def save_meme_template_coordinates(
    tpl: MemeTemplateCoordinateSave,
    db: Session = Depends(get_db),
):
    """Saves drag-and-drop bounding box coordinates from the React Visual Meme Editor."""
    try:
        await asyncio.to_thread(_save_meme_template_sync, db, tpl)
    except Exception as exc:
        logger.exception("Failed to save meme template coordinates | template_id=%s", tpl.id)
        raise HTTPException(status_code=500, detail="Unable to save template coordinates") from exc
    return {
        "message": f"Saved coordinates for template '{tpl.name}'",
        "template_id": tpl.id,
    }

# Wrap the completed app so CORS headers are present even on early 401/503 responses.
app = CORSMiddleware(
    app,
    allow_origins=[
        "http://localhost:3000",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "https://career-pulse-ai-pied.vercel.app",
        settings.FRONTEND_URL.rstrip("/"),
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
