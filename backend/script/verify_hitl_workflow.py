import asyncio
import faulthandler
import logging
from pathlib import Path
import sys
import time
import uuid

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from logging_config import configure_library_warning_filters, configure_logging

configure_logging()
configure_library_warning_filters()
logger = logging.getLogger(__name__)

from pydantic_settings import BaseSettings, SettingsConfigDict


class KeyCheckSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(Path(__file__).resolve().parent.parent / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    GROQ_API_KEY: str = ""
    GOOGLE_API_KEY: str = ""
    GROQ_MODEL: str = ""
    GEMINI_MODEL: str = ""

faulthandler.enable()


def dbg(msg: str) -> None:
    logger.info(msg)


dbg("Script started")
dbg(f"__file__ = {Path(__file__).resolve()}")
dbg(f"cwd      = {Path.cwd()}")

dbg(f"BACKEND_ROOT = {BACKEND_ROOT} (exists={BACKEND_ROOT.exists()})")
dbg(f"sys.path[0] = {sys.path[0]}")

try:
    dbg("Importing langgraph.types.Command...")
    from langgraph.types import Command

    dbg("Importing agents.graph.get_compiled_graph...")
    from agents import graph as graph_module
    from agents.graph import get_compiled_graph

    dbg("Importing cache.redis_client.redis_cache...")
    from cache.redis_client import redis_cache

    dbg("Importing db.models.init_db...")
    from db.models import init_db

    dbg("Importing db.seed_viral_posts.seed_style_database...")
    from db.seed_viral_posts import seed_style_database

    dbg("All project imports succeeded.")
except Exception:
    logger.exception("Failed during module imports")
    sys.exit(1)


async def verify_full_hitl_system(category: str = "ai_news") -> None:
    """Runs an end-to-end debug smoke test of LangGraph HITL pause, revision, Redis cache, and publish."""
    dbg("Entered verify_full_hitl_system()")

    async def dry_run_publish_linkedin_post(
        post_text: str, local_image_path: str | None = None
    ) -> dict[str, str]:
        dbg("Dry-run: LinkedIn publish suppressed by verification script.")
        return {"linkedin_urn": "urn:li:share:verification-dry-run"}

    graph_module.publish_linkedin_post = dry_run_publish_linkedin_post

    dbg("Calling init_db()...")
    init_db()
    dbg("init_db() completed.")

    dbg("Calling seed_style_database()...")
    seed_style_database()
    dbg("seed_style_database() completed.")

    dbg("Awaiting get_compiled_graph()...")
    graph = await get_compiled_graph()
    dbg(f"get_compiled_graph() returned: {type(graph).__name__}")

    thread_id = f"{category}_{uuid.uuid4().hex[:6]}"
    config = {"configurable": {"thread_id": thread_id}}
    dbg(f"Using thread_id={thread_id}")

    try:
        # 1. Trigger workflow -> pauses at human_review_node
        dbg("[1/4] Invoking graph.ainvoke() to reach human_review_node...")
        initial_input = {
            "thread_id": thread_id,
            "category": category,
            "revision_count": 0,
            "status": "drafting",
        }
        res_1 = await graph.ainvoke(initial_input, config=config)
        dbg(f"[1/4] graph.ainvoke() returned keys={list(res_1.keys()) if isinstance(res_1, dict) else type(res_1)}")

        # 2. Verify Redis write-through pending queue lookup latency
        dbg("[2/4] Fetching pending drafts from Redis...")
        start_perf = time.perf_counter()
        pending_drafts = await redis_cache.get_all_pending_threads()
        redis_ms = (time.perf_counter() - start_perf) * 1000
        dbg(f"[2/4] pending_count={len(pending_drafts)} | redis_latency={redis_ms:.2f} ms")

        # 3. Simulate human revision feedback from the HITL chat panel
        revision_feedback = (
            "Make the hook more urgent and update the meme top text to 'AI AGENTS IN 2026'"
        )
        dbg(f"[3/4] Resuming with revision feedback: {revision_feedback!r}")
        res_3 = await graph.ainvoke(
            Command(
                resume={
                    "action": "revise",
                    "feedback": revision_feedback,
                }
            ),
            config=config,
        )
        dbg(f"[3/4] Revision invoke returned keys={list(res_3.keys()) if isinstance(res_3, dict) else type(res_3)}")

        cache_key = f"thread:pending:{thread_id}"
        dbg(f"Reading fast cache key={cache_key}...")
        revised_state = await redis_cache.get_fast_cache(cache_key) or {}
        dbg(
            f"Revision #{revised_state.get('revision_count', '?')} complete "
            f"| meme_top_text={revised_state.get('meme_top_text')!r}"
        )

        # 4. Simulate clicking 'Approve & Publish to LinkedIn'
        dbg("[4/4] Resuming workflow with approve action...")
        final_state = await graph.ainvoke(
            Command(resume={"action": "approve"}),
            config=config,
        )
        dbg(
            f"[4/4] Approved! status={final_state.get('status')!r} "
            f"| linkedin_urn={final_state.get('linkedin_urn')!r}"
        )
        dbg("ALL STEPS PASSED!")
    except Exception:
        logger.exception("Error inside verify_full_hitl_system")
        raise
    finally:
        dbg("Closing redis_cache...")
        await redis_cache.close()
        dbg("redis_cache closed.")


if __name__ == "__main__":
    dbg("__main__ block entered; starting asyncio.run()...")
    try:
        if sys.platform == "win32":
            asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
        asyncio.run(verify_full_hitl_system())
        dbg("asyncio.run() finished cleanly.")
    except Exception:
        logger.exception("Top-level verification failure")
        sys.exit(1)
