import asyncio
import logging
import os
import time
import uuid
from contextlib import asynccontextmanager
from typing import Any, Literal
from urllib.parse import quote

import httpx
from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from langgraph.types import Command
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from logging_config import configure_library_warning_filters, configure_logging

configure_logging()
configure_library_warning_filters()

from agents.graph import get_compiled_graph
from cache.redis_client import redis_cache
from config import settings
from db.models import MemeTemplate, get_db, init_db
from mcp_servers.jobs_mcp import fetch_ai_jobs
from mcp_servers.linkedin_mcp import get_linkedin_credentials, save_linkedin_credentials
from mcp_servers.news_mcp import fetch_latest_ai_news
from mcp_servers.scams_mcp import fetch_ai_scams
logger = logging.getLogger(__name__)

# Ensure static asset directories exist before mounting StaticFiles
os.makedirs("assets/memes/templates", exist_ok=True)
os.makedirs("assets/memes/generated", exist_ok=True)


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

# Allow local React dev server origins to call the API
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000","http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Serve generated memes and static templates directly in the browser
app.mount("/static/memes", StaticFiles(directory="assets/memes"), name="static_memes")


# ------------------------------------------------------------------
# Request Schemas
# ------------------------------------------------------------------
PostCategoryLiteral = Literal["ai_news", "ai_jobs", "ai_scam", "tech_meme"]


class TriggerRequest(BaseModel):
    category: PostCategoryLiteral = "ai_news"


class FeedbackRequest(BaseModel):
    feedback: str = Field(..., min_length=1, description="Revision instructions for the draft or meme.")


class ApproveRequest(BaseModel):
    manual_text: str | None = Field(default=None, description="Optional manual text override before publishing.")
    include_image: bool = True  # If False, meme image will be omitted from the LinkedIn post


class MemeTemplateCoordinateSave(BaseModel):
    id: str
    name: str
    file_path: str
    box_coordinates_json: list[dict[str, int | str]]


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
@app.post("/api/workflows/trigger", tags=["LangGraph HITL Workflows"])
async def trigger_new_draft(req: TriggerRequest):
    """Starts a new LangGraph draft pipeline and pauses at human_review_node."""
    thread_id = f"{req.category}_{uuid.uuid4().hex[:8]}"
    graph = await get_compiled_graph()
    config = {"configurable": {"thread_id": thread_id}}

    initial_state = {
        "thread_id": thread_id,
        "category": req.category,
        "revision_count": 0,
        "status": "drafting",
    }

    try:
        await graph.ainvoke(initial_state, config=config)
        pending = await redis_cache.get_fast_cache(f"thread:pending:{thread_id}")
    except Exception as exc:
        logger.exception("Draft workflow failed | thread_id=%s", thread_id)
        raise HTTPException(status_code=503, detail="Unable to create draft") from exc

    return {
        "message": "Draft created and paused for human review",
        "thread_id": thread_id,
        "draft": pending,
    }


@app.get("/api/workflows/pending", tags=["LangGraph HITL Workflows"])
async def list_pending_drafts():
    """Fetches all paused drafts directly from Redis in <10ms."""
    t0 = time.perf_counter()
    drafts = await redis_cache.get_all_pending_threads()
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


@app.post("/api/workflows/{thread_id}/approve", tags=["LangGraph HITL Workflows"])
async def approve_and_publish(thread_id: str, req: ApproveRequest):
    """Resumes a paused LangGraph thread with 'approve' and publishes to LinkedIn."""
    existing = await redis_cache.get_fast_cache(f"thread:pending:{thread_id}")
    if not existing:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No pending draft found for thread_id '{thread_id}'.",
        )

    graph = await get_compiled_graph()
    config = {"configurable": {"thread_id": thread_id}}

    # If include_image is False, clear the meme local path before publishing
    if not req.include_image:
        # Update the pending post in Redis to clear the image
        await redis_cache.cache_pending_thread(
            existing.get("thread_id", thread_id),
            {
                **existing,
                "meme_local_path": None,
                "meme_web_url": None,
            },
        )
        # Also update the database record
        from db.models import SessionLocal, Post
        from agents.state import PostStatus
        with SessionLocal() as db:
            post_record = db.query(Post).filter_by(thread_id=thread_id).first()
            if post_record:
                post_record.meme_local_path = None
                post_record.meme_web_url = None
                db.commit()

    # Resume the workflow with approve action
    resume_payload = {"action": "approve", "manual_text": req.manual_text}
    if not req.include_image:
        resume_payload["remove_image"] = True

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
        "status": final_state.get("status"),
    }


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
