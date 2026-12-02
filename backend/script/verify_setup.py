import os
import time
from pathlib import Path
from dotenv import load_dotenv
import orjson
import psycopg
import redis
from urllib.parse import urlsplit, urlunsplit

ENV_PATH = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(dotenv_path=ENV_PATH)


def verify_infrastructure() -> None:
    print("Starting Verification...\n")

    # 1. Verify PostgreSQL & pgvector Extension
    raw_db_url = os.getenv(
    "LANGGRAPH_CHECKPOINT_DB_URL") or os.getenv(
    "DATABASE_URL",
    "postgresql://admin:admin_123@localhost:5432/linkedin",
    )

    # Convert SQLAlchemy's postgresql+psycopg:// scheme to standard postgresql:// for psycopg
    if raw_db_url.startswith("postgresql+psycopg://"):
        parts = urlsplit(raw_db_url)
        db_url = urlunsplit(("postgresql", parts.netloc, parts.path, parts.query, parts.fragment))
    else:
        db_url = raw_db_url
    try:
        with psycopg.connect(db_url, connect_timeout=5) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT extname, extversion FROM pg_extension WHERE extname = 'vector';"
                )
                ext = cur.fetchone()
                if ext:
                    print(f"PostgreSQL Connected! pgvector extension active (v{ext[1]})")
                else:
                    print("PostgreSQL connected, but 'vector' extension was NOT found.")
    except Exception as e:
        print(f"PostgreSQL Connection Failed: {e}")

    # 2. Verify Redis + orjson Ultra-Fast Cache
    redis_url = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    try:
        r = redis.from_url(redis_url, socket_connect_timeout=5, socket_timeout=5)
        start_time = time.perf_counter()

        sample_payload = {
            "thread_id": "test-001",
            "category": "ai_news",
            "draft": "Llama 3.3 70B + LangGraph is live!",
            "status": "pending_review",
        }
        r.setex("test:fast_cache", 60, orjson.dumps(sample_payload))
        cached_bytes = r.get("test:fast_cache")
        if cached_bytes is None:
            raise RuntimeError("Cached key 'test:fast_cache' was not found after write.")

        decoded = orjson.loads(cached_bytes)
        elapsed_ms = (time.perf_counter() - start_time) * 1000
        print(f"Redis + orjson Cache Working! Roundtrip time: {elapsed_ms:.2f} ms")
        print(f"  Retrieved Payload: {decoded['draft']}")
        r.delete("test:fast_cache")
    except Exception as e:
        print(f"Redis Connection Failed: {e}")

    print("\nDay 1 & Day 2 Complete! Ready for Day 3 (SQLAlchemy Models & Redis Rate Limiter).")


if __name__ == "__main__":
    verify_infrastructure()