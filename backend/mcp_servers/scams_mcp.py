import asyncio
from typing import Any
import feedparser
import httpx
from mcp.server.fastmcp import FastMCP
from cache.redis_client import redis_cache
from mcp_servers.base_utils import clean_html_to_text, filter_and_cache_unseen_items, normalize_published_at

CACHE_KEY = "cache:mcp:ai_scams"
CACHE_TTL_SECONDS = 1800
PUBLISHED_NAMESPACE = "published:ai_scam"
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AI-Engine-Scraper/1.0"

# Public Reddit Search RSS URL - bypasses Reddit Developer Portal
REDDIT_SCAMS_RSS = (
    "https://www.reddit.com/r/Scams/search.rss?"
    "q=AI+OR+deepfake+OR+%22voice+clone%22+OR+%22job+scam%22&restrict_sr=1&sort=new"
)
GOOGLE_NEWS_SCAMS_RSS = (
    "https://news.google.com/rss/search?"
    "q=%22AI+scam%22+OR+%22deepfake+scam%22+OR+%22voice+cloning+scam%22&hl=en-US&gl=US"
)

scams_mcp = FastMCP("AI_Scams_MCP_Server")


def _extract_entry_html(entry: dict[str, Any], prefer_content: bool = False) -> str:
    """Extract raw HTML from feedparser entry fields safely."""
    if prefer_content:
        content_list = entry.get("content")
        if isinstance(content_list, list) and content_list:
            first = content_list[0]
            if isinstance(first, dict) and first.get("value"):
                return str(first["value"])
    return str(entry.get("summary") or entry.get("description") or "")


async def _fetch_feed_scams(
    client: httpx.AsyncClient,
    source_name: str,
    feed_url: str,
    max_entries: int,
    summary_max_chars: int,
    prefer_content: bool = False,
) -> list[dict[str, Any]]:
    """Fetch and normalize scam reports from a single RSS feed."""
    try:
        resp = await client.get(feed_url)
        resp.raise_for_status()
        parsed = feedparser.parse(resp.text)
    except Exception:
        return []

    items: list[dict[str, Any]] = []
    for entry in parsed.entries[:max_entries]:
        raw_html = _extract_entry_html(entry, prefer_content=prefer_content)
        items.append(
            {
                "source": source_name,
                "title": (entry.get("title") or "").strip(),
                "url": (entry.get("link") or "").strip(),
                "summary": clean_html_to_text(raw_html, max_chars=summary_max_chars),
                "published_at": normalize_published_at(entry.get("published_parsed") or entry.get("updated_parsed") or entry.get("published") or entry.get("updated")),
                "category": "ai_scam",
            }
        )
    return items


@scams_mcp.tool()
async def fetch_ai_scams(
    force_refresh: bool = False,
    max_items: int = 8,
) -> list[dict[str, Any]]:
    """Fetch trending AI scam reports and news without requiring API keys."""
    if max_items <= 0:
        return []

    if not force_refresh:
        cached = await redis_cache.get_fast_cache(CACHE_KEY)
        if cached:
            return cached[:max_items]

    headers = {"User-Agent": USER_AGENT}
    async with httpx.AsyncClient(
        timeout=15.0,
        headers=headers,
        follow_redirects=True,
    ) as client:
        reddit_scams, google_scams = await asyncio.gather(
            _fetch_feed_scams(
                client,
                source_name="Reddit r/Scams",
                feed_url=REDDIT_SCAMS_RSS,
                max_entries=10,
                summary_max_chars=900,
                prefer_content=True,
            ),
            _fetch_feed_scams(
                client,
                source_name="Google News Scam Alert",
                feed_url=GOOGLE_NEWS_SCAMS_RSS,
                max_entries=6,
                summary_max_chars=1200,
                prefer_content=False,
            ),
        )

    raw_scams: list[dict[str, Any]] = [*reddit_scams, *google_scams]
    fresh_scams = await filter_and_cache_unseen_items(
        CACHE_KEY,
        raw_scams,
        ttl_seconds=CACHE_TTL_SECONDS,
        seen_namespace=PUBLISHED_NAMESPACE,
    )
    return fresh_scams[:max_items]