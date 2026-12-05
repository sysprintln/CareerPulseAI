import asyncio
import logging
from contextlib import asynccontextmanager
import os
import uuid
from datetime import datetime, timezone
from textwrap import dedent
from typing import Any, Literal

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.types import Command, interrupt
from PIL import Image, ImageDraw, ImageFont
from pydantic import BaseModel, Field

from agents.llm_wrapper import get_llm_factory
from agents.meme_agent import generate_meme_concept
from agents.prompts import CATEGORY_SYSTEM_PROMPTS
from agents.state import PostState
from cache.redis_client import redis_cache
from config import settings
from db.models import ContentCategory, MemeTemplate, Post, PostStatus, SessionLocal
from db.vector_store import get_embedding, get_style_examples
from mcp_servers.jobs_mcp import fetch_ai_jobs
from mcp_servers.base_utils import normalize_source_url
from mcp_servers.linkedin_mcp import publish_linkedin_post
from mcp_servers.news_mcp import fetch_latest_ai_news, search_topic_news
from mcp_servers.scams_mcp import fetch_ai_scams
from services.meme_editor import revise_meme_captions
from services.meme_service import render_template_meme
from services.pollinations_service import generate_pollinations_meme
from services.post_processor import post_process_linkedin_text
from services.tldr_service import generate_tldr_and_check_db

logger = logging.getLogger("LangGraph_Nodes")


class RevisionPlan(BaseModel):
    """Structured output schema for routing human revision feedback."""

    update_post_text: bool = Field(description="Whether the LinkedIn post copy needs changes.")
    new_post_text: str | None = Field(default=None, description="Updated LinkedIn post text if requested.")
    update_meme: bool = Field(description="Whether the meme top/bottom captions need changes.")
    new_top_text: str | None = Field(default=None, description="Updated top meme text if requested.")
    new_bottom_text: str | None = Field(default=None, description="Updated bottom meme text if requested.")


# ------------------------------------------------------------------
# 1. Ingestion & Smart TL;DR Node
# ------------------------------------------------------------------
async def ingest_and_tldr_node(state: PostState) -> dict[str, Any]:
    category = state["category"]

    topic = (state.get("topic") or "").strip()
    if topic and category in ("ai_news", "tech_meme"):
        items = await search_topic_news(topic, max_items=10)
    elif category in ("ai_news", "tech_meme"):
        items = await fetch_latest_ai_news(force_refresh=True, max_items=10)
    elif category == "ai_jobs":
        items = await fetch_ai_jobs(force_refresh=True, max_items=10)
        if topic:
            terms = [term.lower() for term in topic.split() if len(term) > 2]
            items = [item for item in items if any(term in (item.get("title", "") + " " + item.get("summary", "")).lower() for term in terms)]
    else:
        items = await fetch_ai_scams(force_refresh=True, max_items=10)
        if topic:
            terms = [term.lower() for term in topic.split() if len(term) > 2]
            items = [item for item in items if any(term in (item.get("title", "") + " " + item.get("summary", "")).lower() for term in terms)]

    chosen = None
    for candidate in items:
        if await redis_cache.mark_url_seen_if_new(normalize_source_url(candidate["url"])):
            chosen = candidate
            break
    if chosen is None:
        raise ValueError(f"No fresh source available for category {category}. Please refresh the source feeds and retry.")

    with SessionLocal() as db:
        seen = await generate_tldr_and_check_db(
            db=db,
            url=chosen["url"],
            title=chosen["title"],
            raw_content=chosen["summary"],
            category=ContentCategory(category),
        )
        tldr = seen.tldr_summary

    return {
        "source_title": chosen["title"],
        "source_url": chosen["url"],
        "published_at": chosen.get("published_at", ""),
        "source_tldr": tldr,
        "status": "drafting",
    }


# ------------------------------------------------------------------
# 2. pgvector RAG Style Retriever Node
# ------------------------------------------------------------------
def _fetch_rag_examples_sync(category: str, tldr: str) -> list[str]:
    with SessionLocal() as db:
        return get_style_examples(db, ContentCategory(category), tldr, limit=2)


async def rag_retrieve_node(state: PostState) -> dict[str, Any]:
    examples = await asyncio.to_thread(
        _fetch_rag_examples_sync,
        state["category"],
        state["source_tldr"],
    )
    return {"rag_style_examples": examples}


# ------------------------------------------------------------------
# 3. Draft Post + Organic LinkedIn Spacing Node
# ------------------------------------------------------------------
async def draft_post_node(state: PostState) -> dict[str, Any]:
    llm = get_llm_factory()
    category = state["category"]
    sys_prompt = CATEGORY_SYSTEM_PROMPTS.get(category, CATEGORY_SYSTEM_PROMPTS["ai_news"])
    style_context = "\n---\n".join(state.get("rag_style_examples", [])) or "None provided."

    user_prompt = dedent(f"""
        Source Title: {state['source_title']}
        Source Link: {state['source_url']}

        Dense TL;DR Facts:
        {state['source_tldr']}

        User Topic Focus: {state.get('topic') or 'Use the source topic naturally.'}

        Reference Viral Style Examples:
        {style_context}

        Write the final LinkedIn post now:
    """).strip()

    resp = await llm.ainvoke([
        SystemMessage(content=sys_prompt),
        HumanMessage(content=user_prompt),
    ])
    clean_draft = post_process_linkedin_text(str(resp.content))
    return {"draft_text": clean_draft}


# ------------------------------------------------------------------
# 4. Free Meme Generator Node (Pillow + Pollinations Binary)
# ------------------------------------------------------------------
def _render_local_template_sync(
    template_id: str,
    output_path: str,
    top_text: str,
    bottom_text: str,
) -> None:
    os.makedirs(os.path.dirname(output_path), exist_ok=True)

    with SessionLocal() as db:
        tpl = db.query(MemeTemplate).filter_by(id=template_id).first() or db.query(MemeTemplate).first()

    if tpl is not None and os.path.isfile(tpl.file_path):
        template_path = tpl.file_path
        box_coordinates = tpl.box_coordinates_json
    else:
        # Use the bundled Drake image when the database is not seeded or its
        # registered template path is unavailable in the deployment volume.
        template_path = os.path.realpath(
            os.path.join(os.path.dirname(__file__), "..", "assets", "memes", "templates", "drake.jpg")
        )
        if not os.path.isfile(template_path):
            raise FileNotFoundError(
                "No registered meme template and bundled fallback is missing: "
                f"{template_path}"
            )
        box_coordinates = [
            {"label": "top", "x": 350, "y": 40, "w": 320, "h": 240},
            {"label": "bottom", "x": 350, "y": 340, "w": 320, "h": 240},
        ]
        logger.warning(
            "No usable database meme template; using bundled fallback | template_path=%s",
            template_path,
        )

    try:
        render_template_meme(
            template_path=template_path,
            output_path=output_path,
            box_coords=box_coordinates,
            texts=[top_text, bottom_text],
        )
    except Exception:
        logger.exception("Template rendering failed; creating a local caption-card meme.")
        image = Image.new("RGB", (800, 800), color=(24, 31, 43))
        draw = ImageDraw.Draw(image)
        font = ImageFont.load_default(size=36)
        small_font = ImageFont.load_default(size=24)
        draw.rounded_rectangle((40, 40, 760, 760), radius=32, fill=(37, 49, 66))
        draw.rectangle((40, 40, 760, 130), fill=(16, 185, 129))
        draw.text((70, 68), "TECH MEME", font=small_font, fill=(10, 25, 22))

        def draw_caption(text: str, top: int, bottom: int) -> None:
            words = (text or "").strip().split()
            lines: list[str] = []
            current = ""
            for word in words:
                candidate = f"{current} {word}".strip()
                if draw.textbbox((0, 0), candidate, font=font)[2] <= 640:
                    current = candidate
                else:
                    if current:
                        lines.append(current)
                    current = word
            if current:
                lines.append(current)
            line_height = 48
            lines = lines[:max(1, (bottom - top) // line_height)]
            y = top + max(0, (bottom - top - len(lines) * line_height) // 2)
            for line in lines:
                width = draw.textbbox((0, 0), line, font=font)[2]
                draw.text(((800 - width) // 2, y), line, font=font, fill="white")
                y += line_height

        draw_caption(top_text, 170, 390)
        draw.line((100, 410, 700, 410), fill=(16, 185, 129), width=4)
        draw_caption(bottom_text, 430, 650)
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        image.save(output_path, format="PNG")
        logger.info("Saved local caption-card meme to %s", output_path)


async def generate_meme_node(state: PostState) -> dict[str, Any]:
    concept = await generate_meme_concept(state["source_tldr"], state["category"])

    mode = concept.get("mode", "template")
    template_id = concept.get("template_id", "drake_hotline")
    top_text = concept.get("top_text", "WRITING BOILERPLATE CODE")
    bottom_text = concept.get("bottom_text", "BUILDING LANGGRAPH AGENTS")

    output_filename = f"meme_{state['thread_id']}_{uuid.uuid4().hex[:6]}.png"
    output_path = f"assets/memes/generated/{output_filename}"

    try:
        if mode == "ai_custom" and concept.get("ai_image_prompt"):
            await generate_pollinations_meme(
                prompt=concept["ai_image_prompt"],
                header_text=f"{top_text} — {bottom_text}",
                output_path=output_path,
            )
        else:
            await asyncio.to_thread(
                _render_local_template_sync,
                template_id,
                output_path,
                top_text,
                bottom_text,
            )
    except Exception:
        logger.exception(
            "Meme image generation failed; rendering the bundled local template instead."
        )
        await asyncio.to_thread(
            _render_local_template_sync,
            "drake_hotline",
            output_path,
            top_text,
            bottom_text,
        )

    updated_draft = state["draft_text"]
    if state["category"] == "tech_meme" and concept.get("linkedin_caption"):
        updated_draft = post_process_linkedin_text(concept["linkedin_caption"])

    return {
        "draft_text": updated_draft,
        "meme_mode": mode,
        "meme_template_id": template_id,
        "meme_top_text": top_text,
        "meme_bottom_text": bottom_text,
        "meme_local_path": output_path,
        "meme_web_url": f"/static/memes/generated/{output_filename}",
    }


# ------------------------------------------------------------------
# 5. Human Review Interrupt + Redis Write-Through Cache
# ------------------------------------------------------------------
def _upsert_pending_post_sync(state: PostState) -> None:
    with SessionLocal() as db:
        existing = db.query(Post).filter_by(thread_id=state["thread_id"]).first()
        if not existing:
            db.add(
                Post(
                    thread_id=state["thread_id"],
                    category=ContentCategory(state["category"]),
                    source_url=state.get("source_url"),
                    source_tldr=state.get("source_tldr"),
                    draft_text=state["draft_text"],
                    meme_template_id=state.get("meme_template_id"),
                    meme_local_path=state.get("meme_local_path"),
                    meme_top_text=state.get("meme_top_text"),
                    meme_bottom_text=state.get("meme_bottom_text"),
                    revision_count=state.get("revision_count", 0),
                    status=PostStatus.PENDING_REVIEW,
                )
            )
        else:
            existing.draft_text = state["draft_text"]
            existing.meme_local_path = state.get("meme_local_path")
            existing.meme_top_text = state.get("meme_top_text")
            existing.meme_bottom_text = state.get("meme_bottom_text")
            existing.revision_count = state.get("revision_count", 0)
            existing.status = PostStatus.PENDING_REVIEW
        db.commit()


async def human_review_node(state: PostState) -> Command[Literal["publish_node", "reviser_node"]]:
    """
    1. Mirrors current draft state into Redis for <10ms React dashboard loads.
    2. Upserts the draft in PostgreSQL `posts`.
    3. Calls LangGraph `interrupt()` to pause until the user approves or requests revisions.
    """
    pending_payload = {
        "thread_id": state["thread_id"],
        "category": state["category"],
        "source_title": state.get("source_title", ""),
        "source_url": state.get("source_url", ""),
        "published_at": state.get("published_at", ""),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "draft_text": state["draft_text"],
        "meme_template_id": state.get("meme_template_id"),
        "meme_top_text": state.get("meme_top_text"),
        "meme_bottom_text": state.get("meme_bottom_text"),
        "meme_web_url": state.get("meme_web_url"),
        "upload_media_url": state.get("upload_media_url"),
        "upload_media_type": state.get("upload_media_type"),
        "revision_count": state.get("revision_count", 0),
        "status": "pending_review",
    }

    await redis_cache.cache_pending_thread(state["thread_id"], pending_payload)
    await asyncio.to_thread(_upsert_pending_post_sync, state)

    if state.get("auto_approve", False):
        logger.warning("Workflow auto-approved from saved setting | thread_id=%s", state["thread_id"])
        human_decision = {
            "action": "approve",
            "include_image": True,
            "publish_linkedin": True,
            "publish_reddit": False,
        }
    else:
        human_decision = interrupt(pending_payload)
    action = human_decision.get("action", "revise")

    if action == "approve":
        final_text = human_decision.get("manual_text") or state["draft_text"]
        return Command(
            goto="publish_node",
            update={
                "draft_text": final_text,
                "include_image": human_decision.get("include_image", True),
                "upload_media_path": human_decision.get("media_path"),
                "upload_media_type": human_decision.get("media_type"),
                "publish_linkedin": human_decision.get("publish_linkedin", True),
                "publish_reddit": human_decision.get("publish_reddit", False),
                "status": "approved",
            },
        )

    return Command(
        goto="reviser_node",
        update={
            "human_feedback": human_decision.get("feedback", ""),
            "revision_count": state.get("revision_count", 0) + 1,
            "status": "drafting",
        },
    )


# ------------------------------------------------------------------
# 6. Smart Reviser Node (Edits Post Text, Meme Captions, or Both)
# ------------------------------------------------------------------
async def reviser_node(state: PostState) -> dict[str, Any]:
    llm = get_llm_factory().with_structured_output(RevisionPlan)
    feedback = state.get("human_feedback", "")

    router_prompt = (
        "You are a revision assistant for a LinkedIn post & meme generator. "
        "Analyze the human's revision instructions and determine whether to update "
        "the LinkedIn post text, the meme captions, or both."
    )
    user_msg = dedent(f"""
        Current LinkedIn Post:
        {state['draft_text']}

        Current Meme Top Text: {state.get('meme_top_text')}
        Current Meme Bottom Text: {state.get('meme_bottom_text')}

        Human Revision Instruction:
        {feedback}
    """).strip()

    plan: RevisionPlan = await llm.ainvoke([
        SystemMessage(content=router_prompt),
        HumanMessage(content=user_msg),
    ])

    updates: dict[str, Any] = {}

    if plan.update_post_text and plan.new_post_text:
        updates["draft_text"] = post_process_linkedin_text(plan.new_post_text)

    if plan.update_meme:
        new_top = plan.new_top_text or state.get("meme_top_text") or ""
        new_bottom = plan.new_bottom_text or state.get("meme_bottom_text") or ""

        rev_meme = await asyncio.to_thread(
            revise_meme_captions,
            template_id=state.get("meme_template_id") or "drake_hotline",
            new_top_text=new_top,
            new_bottom_text=new_bottom,
        )
        updates.update({
            "meme_top_text": new_top,
            "meme_bottom_text": new_bottom,
            "meme_local_path": rev_meme["local_path"],
            "meme_web_url": rev_meme["web_url"],
        })

    return updates


# ------------------------------------------------------------------
# 7. Publish to LinkedIn + Evict Redis Cache + Save RAG Embedding
# ------------------------------------------------------------------
def _finalize_published_post_sync(
    thread_id: str,
    urn: str | None,
    draft_text: str,
    published_linkedin: bool,
    published_reddit: bool,
    reddit_url: str | None,
) -> None:
    embedding = get_embedding(draft_text)
    with SessionLocal() as db:
        post_record = db.query(Post).filter_by(thread_id=thread_id).first()
        if post_record:
            post_record.status = PostStatus.PUBLISHED
            if urn:
                post_record.linkedin_urn = urn
            post_record.reddit_url = reddit_url
            post_record.published_linkedin = published_linkedin
            post_record.published_reddit = published_reddit
            post_record.embedding = embedding
            db.commit()

def _remove_generated_meme_sync(image_path: str | None) -> None:
    if not image_path:
        return

    allowed_dirs = [
        os.path.realpath(os.path.join("assets", "memes", "generated")),
        os.path.realpath(os.path.join("assets", "memes", "uploads")),
    ]
    target_path = os.path.realpath(image_path)
    try:
        if not any(os.path.commonpath([directory, target_path]) == directory for directory in allowed_dirs):
            logger.warning("Skipping cleanup for media outside managed directories: %s", image_path)
            return
        if os.path.isfile(target_path):
            os.remove(target_path)
    except (OSError, ValueError):
        logger.exception("Failed to remove published meme image: %s", image_path)

async def publish_node(state: PostState) -> dict[str, Any]:
    selected_media_path = None
    selected_media_type = None
    if state.get("include_image", True):
        selected_media_path = state.get("upload_media_path") or state.get("meme_local_path")
        selected_media_type = state.get("upload_media_type") if state.get("upload_media_path") else ("image" if selected_media_path else None)
    results: dict[str, Any] = {}
    errors: dict[str, str] = {}
    if state.get("publish_linkedin", True):
        try:
            results["linkedin"] = await publish_linkedin_post(
                post_text=state["draft_text"],
                local_image_path=selected_media_path,
                media_type=selected_media_type,
            )
        except Exception as exc:
            logger.exception("LinkedIn publishing failed | thread_id=%s", state["thread_id"])
            errors["linkedin"] = str(exc)

    if state.get("publish_reddit", False):
        try:
            from mcp_servers.reddit_publisher import publish_reddit_post

            results["reddit"] = await publish_reddit_post(
                title=state.get("source_title") or "AI update",
                body=state["draft_text"],
            )
        except Exception as exc:
            logger.exception("Reddit publishing failed | thread_id=%s", state["thread_id"])
            errors["reddit"] = str(exc)

    if not results:
        raise RuntimeError("Publishing failed for every selected platform: " + "; ".join(errors.values()))
    urn = results.get("linkedin", {}).get("linkedin_urn")
    reddit_url = results.get("reddit", {}).get("url")
    await redis_cache.evict_pending_thread(state["thread_id"])
    await asyncio.to_thread(
        _finalize_published_post_sync,
        state["thread_id"],
        urn,
        state["draft_text"],
        "linkedin" in results,
        "reddit" in results,
        reddit_url,
    )
    await asyncio.to_thread(_remove_generated_meme_sync, state.get("meme_local_path"))
    await asyncio.to_thread(_remove_generated_meme_sync, state.get("upload_media_path"))


    return {"status": "published", "linkedin_urn": urn, "reddit_url": reddit_url, "platform_results": results, "platform_errors": errors}


# Keep the async PostgreSQL checkpointer open for the process lifetime so
# interrupt/resume state survives between API requests.
_checkpointer_context = None
_compiled_graph = None


async def get_compiled_graph():
    """Build and cache the HITL workflow with a PostgreSQL checkpointer."""
    global _checkpointer_context, _compiled_graph

    if _compiled_graph is not None:
        return _compiled_graph

    from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
    from langgraph.graph import END, START, StateGraph
    from psycopg import AsyncConnection
    from psycopg.rows import dict_row

    workflow = StateGraph(PostState)
    workflow.add_node("ingest_and_tldr_node", ingest_and_tldr_node)
    workflow.add_node("rag_retrieve_node", rag_retrieve_node)
    workflow.add_node("draft_post_node", draft_post_node)
    workflow.add_node("generate_meme_node", generate_meme_node)
    workflow.add_node("human_review_node", human_review_node)
    workflow.add_node("reviser_node", reviser_node)
    workflow.add_node("publish_node", publish_node)

    workflow.add_edge(START, "ingest_and_tldr_node")
    workflow.add_edge("ingest_and_tldr_node", "rag_retrieve_node")
    workflow.add_edge("rag_retrieve_node", "draft_post_node")
    workflow.add_edge("draft_post_node", "generate_meme_node")
    workflow.add_edge("generate_meme_node", "human_review_node")
    workflow.add_edge("reviser_node", "human_review_node")
    workflow.add_edge("publish_node", END)

    @asynccontextmanager
    async def open_checkpointer_connection():
        # Disable prepared statements for compatibility with PostgreSQL poolers
        # that may reuse server connections across client connections.
        async with await AsyncConnection.connect(
            settings.psycopg_database_url,
            autocommit=True,
            prepare_threshold=None,
            row_factory=dict_row,
        ) as conn:
            yield AsyncPostgresSaver(conn=conn)

    _checkpointer_context = open_checkpointer_connection()
    checkpointer = await _checkpointer_context.__aenter__()
    await checkpointer.setup()
    _compiled_graph = workflow.compile(checkpointer=checkpointer)
    return _compiled_graph
