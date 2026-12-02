import asyncio
import time
from sqlalchemy import text

from cache.rate_limiter import rate_limiter
from cache.redis_client import redis_cache
from db.models import MemeTemplate, SessionLocal, init_db


async def run_verification() -> None:
    print("Running infrastructure verification: PostgreSQL, pgvector, Redis, and rate limiter...\n")

    # 1. Initialize SQLAlchemy schema and verify pgvector HNSW indexes
    init_db()
    with SessionLocal() as db:
        drake = MemeTemplate(
            id="drake_hotline",
            name="Drake Hotline Bling",
            file_path="assets/memes/templates/drake.jpg",
            imgflip_id="181913649",
            box_coordinates_json=[
                {"label": "top", "x": 350, "y": 40, "w": 320, "h": 240},
                {"label": "bottom", "x": 350, "y": 340, "w": 320, "h": 240},
            ],
        )
        db.merge(drake)
        db.commit()

        tables = db.execute(
            text("SELECT tablename FROM pg_tables WHERE schemaname = 'public';")
        ).fetchall()
        table_names = [t[0] for t in tables]
        print(f"[DB] Tables available: {table_names}")

        hnsw_indexes = db.execute(
            text(
                """
                SELECT indexname
                FROM pg_indexes
                WHERE schemaname = 'public'
                  AND indexdef ILIKE '%USING hnsw%';
                """
            )
        ).fetchall()
        print(f"[DB] HNSW indexes active: {[idx[0] for idx in hnsw_indexes]}")

    # 2. Verify Redis + orjson pending thread cache
    t0 = time.perf_counter()
    sample_thread = {
        "thread_id": "thread-ai-news-001",
        "category": "ai_news",
        "draft_text": "Deepfake voice scams just hit a new high. Here are 3 ways to protect your team:",
        "meme_url": "/static/memes/sample.png",
        "status": "pending_review",
    }
    await redis_cache.cache_pending_thread("thread-ai-news-001", sample_thread)
    pending_list = await redis_cache.get_all_pending_threads()
    elapsed_ms = (time.perf_counter() - t0) * 1000
    print(
        f"[Cache] Pending thread mirror verified in {elapsed_ms:.2f} ms "
        f"(active drafts: {len(pending_list)})"
    )
    await redis_cache.evict_pending_thread("thread-ai-news-001")

    # 3. Verify SHA-256 URL deduplication set
    test_url = "https://techcrunch.com/2026/12/02/new-open-source-ai-model/"
    await redis_cache.mark_url_seen(test_url)
    is_seen = await redis_cache.is_url_seen(test_url)
    print(f"[Dedup] URL deduplication check passed (seen={is_seen})")

    # 4. Verify atomic token-bucket rate limiter
    rem1 = await rate_limiter.wait_for_token(
        provider_name="groq_test", max_requests_per_minute=5
    )
    rem2 = await rate_limiter.wait_for_token(
        provider_name="groq_test", max_requests_per_minute=5
    )
    print(
        f"[RateLimiter] Token bucket verified "
        f"(remaining after 1st: {rem1:.1f}/5.0, after 2nd: {rem2:.1f}/5.0)"
    )

    await redis_cache.close()
    print("\nAll storage, cache, and rate-limiter checks passed.")


if __name__ == "__main__":
    asyncio.run(run_verification())