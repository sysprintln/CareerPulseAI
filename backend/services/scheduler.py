import asyncio
import uuid
from typing import Any

from celery import Celery
from celery.schedules import crontab
from celery.utils.log import get_task_logger

from agents.graph import get_compiled_graph
from cache.redis_client import redis_cache
from config import settings
from logging_config import configure_logging

configure_logging()

logger = get_task_logger(__name__)

# Maintain a single event loop per Celery worker process so async DB/Redis
# connection pools (e.g., LangGraph checkpointers) stay bound to an active loop.
_worker_loop: asyncio.AbstractEventLoop | None = None


def _run_async(coro):
    """Executes an async coroutine on the worker's persistent event loop."""
    global _worker_loop
    if _worker_loop is None or _worker_loop.is_closed():
        _worker_loop = asyncio.new_event_loop()
        asyncio.set_event_loop(_worker_loop)
    return _worker_loop.run_until_complete(coro)


celery_app = Celery(
    "linkedin_influencer_scheduler",
    broker=settings.REDIS_URL,
    backend=settings.REDIS_URL,
)

celery_app.conf.update(
    timezone="Asia/Singapore",
    enable_utc=True,
    worker_concurrency=1,  # Strict single concurrency to protect free Groq/Gemini RPM
    worker_prefetch_multiplier=1,  # Prevent worker from prefetching countdown tasks early
    task_acks_late=True,
    result_expires=3600,  # Clean up task metadata in Redis after 1 hour
    beat_schedule={
        "morning-8am-batch-drafts": {
            "task": "services.scheduler.schedule_morning_batch",
            "schedule": crontab(hour=8, minute=0),
        }
    },
)

MORNING_BATCH_CATEGORIES: tuple[str, ...] = (
    "ai_news",
    "ai_jobs",
    "ai_scam",
    "tech_meme",
)
BATCH_STAGGER_SECONDS = 15 * 60


@celery_app.task(
    name="services.scheduler.run_category_workflow",
    bind=True,
    autoretry_for=(Exception,),
    retry_backoff=30,
    retry_backoff_max=300,
    retry_jitter=True,
    max_retries=3,
)
def run_category_workflow(self, category: str) -> dict[str, Any]:
    """Runs one category workflow and leaves its draft for manual review."""

    async def _execute() -> dict[str, Any]:
        thread_id = f"{category}_{uuid.uuid4().hex[:8]}"
        logger.info("Starting LangGraph workflow | thread_id=%s category=%s", thread_id, category)

        graph = await get_compiled_graph()
        config = {"configurable": {"thread_id": thread_id}}
        initial_state = {
            "thread_id": thread_id,
            "category": category,
            "revision_count": 0,
            "status": "drafting",
            "auto_approve": await redis_cache.get_auto_pilot_enabled(),
            "publish_linkedin": True,
            "publish_reddit": False,
        }

        final_state = await graph.ainvoke(initial_state, config=config)
        final_status = final_state.get("status", "paused_for_review")
        logger.info("Scheduled workflow completed | thread_id=%s status=%s", thread_id, final_status)
        return {"thread_id": thread_id, "category": category, "status": final_status}

    try:
        return _run_async(_execute())
    except Exception:
        logger.exception("Category workflow failed | category=%s retry=%s", category, self.request.retries)
        raise


@celery_app.task(name="services.scheduler.schedule_morning_batch")
def schedule_morning_batch() -> dict[str, Any]:
    """
    Queues daily drafts spaced 15 minutes apart for manual review.
    """
    try:
        queued_tasks = []
        for idx, category in enumerate(MORNING_BATCH_CATEGORIES):
            delay = idx * BATCH_STAGGER_SECONDS
            async_result = run_category_workflow.apply_async(
                args=[category],
                countdown=delay,
            )
            queued_tasks.append(
                {
                    "category": category,
                    "task_id": async_result.id,
                    "countdown_sec": delay,
                }
            )

        logger.info("Scheduled %d morning drafts: %s", len(queued_tasks), queued_tasks)
        return {"queued_count": len(queued_tasks), "tasks": queued_tasks}
    except Exception:
        logger.exception("Failed to schedule morning batch")
        raise
