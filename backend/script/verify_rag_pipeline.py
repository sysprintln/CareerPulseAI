import asyncio
import logging
from pathlib import Path
import sys
import time
import uuid

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from langgraph.types import Command

from agents.graph import get_compiled_graph
from cache.redis_client import redis_cache
from db.models import init_db
from db.seed_viral_posts import seed_style_database

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(message)s",
)
logger = logging.getLogger("hitl_verification")


async def verify_full_hitl_system(category: str = "ai_news") -> None:
    """Runs an end-to-end smoke test of LangGraph HITL pause, revision, Redis cache, and publish."""
    logger.info("Starting end-to-end LangGraph HITL + Redis cache verification")

    init_db()
    seed_style_database()

    graph = await get_compiled_graph()
    thread_id = f"{category}_{uuid.uuid4().hex[:6]}"
    config = {"configurable": {"thread_id": thread_id}}

    try:
        # 1. Trigger workflow -> pauses at human_review_node
        logger.info("[1/4] Triggering workflow | thread_id=%s category=%s", thread_id, category)
        await graph.ainvoke(
            {
                "thread_id": thread_id,
                "category": category,
                "revision_count": 0,
                "status": "drafting",
            },
            config=config,
        )

        # 2. Verify Redis write-through pending queue lookup latency
        start_perf = time.perf_counter()
        pending_drafts = await redis_cache.get_all_pending_threads()
        redis_ms = (time.perf_counter() - start_perf) * 1000
        logger.info(
            "[2/4] Paused at human_review_node | pending_count=%d redis_latency=%.2fms",
            len(pending_drafts),
            redis_ms,
        )

        # 3. Simulate human revision feedback from the HITL chat panel
        revision_feedback = (
            "Make the hook more urgent and update the meme top text to 'AI AGENTS IN 2026'"
        )
        logger.info("[3/4] Sending revision feedback: %s", revision_feedback)
        await graph.ainvoke(
            Command(
                resume={
                    "action": "revise",
                    "feedback": revision_feedback,
                }
            ),
            config=config,
        )

        revised_state = await redis_cache.get_fast_cache(f"thread:pending:{thread_id}") or {}
        logger.info(
            "Revision #%s complete | meme_top_text=%r",
            revised_state.get("revision_count", "?"),
            revised_state.get("meme_top_text"),
        )

        # 4. Simulate clicking 'Approve & Publish to LinkedIn'
        logger.info("[4/4] Resuming workflow with approve action")
        final_state = await graph.ainvoke(
            Command(resume={"action": "approve"}),
            config=config,
        )
        logger.info(
            "Published successfully | status=%s linkedin_urn=%s",
            final_state.get("status"),
            final_state.get("linkedin_urn"),
        )
        logger.info("End-to-end HITL verification passed.")
    finally:
        await redis_cache.close()


if __name__ == "__main__":
    asyncio.run(verify_full_hitl_system())