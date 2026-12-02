import asyncio
import sys
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from cache.redis_client import redis_cache
from mcp_servers.jobs_mcp import fetch_ai_jobs
from mcp_servers.linkedin_mcp import publish_linkedin_post
from mcp_servers.news_mcp import fetch_latest_ai_news
from mcp_servers.scams_mcp import fetch_ai_scams

ScraperFetcher = Callable[..., Awaitable[list[Any]]]


async def benchmark_scraper(
    label: str,
    fetcher: ScraperFetcher,
    max_items: int = 3,
) -> None:
    """Measure cold fetch latency versus warm Redis cache latency for a scraper."""
    t0 = time.perf_counter()
    cold_items = await fetcher(force_refresh=True, max_items=max_items)
    t_cold = (time.perf_counter() - t0) * 1000

    t1 = time.perf_counter()
    warm_items = await fetcher(force_refresh=False, max_items=max_items)
    t_warm = (time.perf_counter() - t1) * 1000

    print(
        f"{label}: Cold={t_cold:.0f}ms ({len(cold_items)} items) | "
        f"Warm={t_warm:.2f}ms ({len(warm_items)} items)"
    )


async def verify_scrapers_and_publisher() -> None:
    print("Starting MCP scraper and publisher benchmark...\n")

    try:
        await benchmark_scraper("AI News", fetch_latest_ai_news, max_items=3)
        await benchmark_scraper("AI Jobs", fetch_ai_jobs, max_items=3)
        await benchmark_scraper("AI Scams", fetch_ai_scams, max_items=3)

        result = await publish_linkedin_post(
            "MCP scraper and publisher verification check succeeded.",
            dry_run=True,
        )
        print(f"\nLinkedIn Publisher (dry run): {result['linkedin_urn']}")
        print("\nVerification complete.")
    finally:
        await redis_cache.close()


if __name__ == "__main__":
    asyncio.run(verify_scrapers_and_publisher())