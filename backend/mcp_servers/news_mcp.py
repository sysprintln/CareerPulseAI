import asyncio
import re
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlencode
import feedparser
import httpx
from mcp.server.fastmcp import FastMCP
from cache.redis_client import redis_cache
from mcp_servers.base_utils import clean_html_to_text, filter_and_cache_unseen_items, normalize_published_at

CACHE_KEY = "cache:mcp:ai_news"
CACHE_TTL_SECONDS = 3600
TRENDING_CACHE_KEY_PREFIX = "cache:mcp:trending:"
TRENDING_CACHE_TTL_SECONDS = 30 * 60
TRENDING_TIME_FILTERS = {
    "30m": "30m",
    "3h": "3h",
    "6h": "6h",
    "12h": "12h",
    "24h": "1d",
}
TRENDING_TIME_DELTAS = {
    "30m": timedelta(minutes=30),
    "3h": timedelta(hours=3),
    "6h": timedelta(hours=6),
    "12h": timedelta(hours=12),
    "24h": timedelta(hours=24),
}
PUBLISHED_NAMESPACE = "published:ai_news"
HN_TOP_STORIES_URL = "https://hacker-news.firebaseio.com/v0/topstories.json"
HN_ITEM_URL = "https://hacker-news.firebaseio.com/v0/item/{item_id}.json"

AI_RSS_FEEDS: tuple[tuple[str, str], ...] = (
    ("TechCrunch AI", "https://techcrunch.com/category/artificial-intelligence/feed/"),
    ("MIT Tech Review AI", "https://www.technologyreview.com/topic/artificial-intelligence/feed"),
    ("OpenAI News", "https://openai.com/news/rss.xml"),
)

AI_KEYWORDS = (
    "ai",
    "llm",
    "gpt",
    "claude",
    "gemini",
    "llama",
    "deepfake",
    "agent",
    "openai",
    "nvidia",
)
# Match whole words/tokens so substrings like "mail" or "agentic" don't cause false positives
_AI_KEYWORD_RE = re.compile(
    r"\b(?:" + "|".join(re.escape(kw) for kw in AI_KEYWORDS) + r")\b",
    re.IGNORECASE,
)

news_mcp = FastMCP("AI_News_MCP_Server")

def _filter_items_to_timeframe(
    items: list[dict[str, Any]], timeframe: str, now: datetime | None = None
) -> list[dict[str, Any]]:
    """Return only dated stories within the selected time window."""
    current_time = now or datetime.now(timezone.utc)
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=timezone.utc)
    cutoff = current_time - TRENDING_TIME_DELTAS.get(
        timeframe, TRENDING_TIME_DELTAS["24h"]
    )
    valid_items = []
    for item in items:
        published_at = item.get("published_at")
        if not published_at:
            continue
        try:
            published_time = datetime.fromisoformat(
                str(published_at).replace("Z", "+00:00")
            )
            if published_time.tzinfo is None:
                published_time = published_time.replace(tzinfo=timezone.utc)
            published_time = published_time.astimezone(timezone.utc)
        except (TypeError, ValueError):
            continue
        if cutoff <= published_time <= current_time:
            valid_items.append(item)
    return valid_items


async def search_topic_news(
    topic: str,
    max_items: int = 12,
    timeframe: str = "24h",
    force_refresh: bool = False,
) -> list[dict[str, Any]]:
    """Search Google News RSS for a topic within the requested time window."""
    query = topic.strip()
    if not query or max_items <= 0:
        return []
    time_filter = TRENDING_TIME_FILTERS.get(timeframe, TRENDING_TIME_FILTERS["24h"])
    cache_key = f"{TRENDING_CACHE_KEY_PREFIX}{query.casefold()}:{timeframe}:{max_items}"
    if force_refresh:
        await redis_cache.delete_cache(cache_key)
    else:
        cached = await redis_cache.get_fast_cache(cache_key)
        if cached is not None:
            fresh_cached = _filter_items_to_timeframe(cached, timeframe)
            if fresh_cached == cached:
                return cached
            if fresh_cached:
                return fresh_cached
            await redis_cache.delete_cache(cache_key)

    feed_url = "https://news.google.com/rss/search?" + urlencode(
        {"q": f"{query} when:{time_filter}", "hl": "en-US", "gl": "US", "ceid": "US:en"}
    )
    async with httpx.AsyncClient(timeout=12.0, follow_redirects=True) as client:
        try:
            response = await client.get(feed_url)
            response.raise_for_status()
            parsed = feedparser.parse(response.text)
        except Exception:
            return []
    items = []
    for entry in parsed.entries[:max_items]:
        title = (entry.get("title") or "").strip()
        url = (entry.get("link") or "").strip()
        if not title or not url:
            continue
        items.append({
            "source": "Google News",
            "title": title,
            "url": url,
            "summary": clean_html_to_text(entry.get("summary") or entry.get("description") or ""),
            "published_at": normalize_published_at(entry.get("published_parsed") or entry.get("updated_parsed") or entry.get("published") or entry.get("updated")),
            "category": "ai_news",
            "topic": query,
        })
    items = _filter_items_to_timeframe(items, timeframe)
    if items:
        await redis_cache.set_fast_cache(
            cache_key, items, ttl_seconds=TRENDING_CACHE_TTL_SECONDS
        )
    return items


async def _fetch_rss_feed(
    client: httpx.AsyncClient,
    source_name: str,
    feed_url: str,
    max_entries: int = 4,
) -> list[dict[str, Any]]:
    """Fetch and normalize entries from a single RSS/Atom feed."""
    try:
        resp = await client.get(feed_url)
        resp.raise_for_status()
        parsed = feedparser.parse(resp.text)
    except Exception:
        return []

    items: list[dict[str, Any]] = []
    for entry in parsed.entries[:max_entries]:
        raw_summary = entry.get("description") or entry.get("summary") or ""
        items.append(
            {
                "source": source_name,
                "title": (entry.get("title") or "").strip(),
                "url": (entry.get("link") or "").strip(),
                "summary": clean_html_to_text(raw_summary),
                "published_at": normalize_published_at(entry.get("published_parsed") or entry.get("updated_parsed") or entry.get("published") or entry.get("updated")),
                "category": "ai_news",
            }
        )
    return items


async def _fetch_hn_ai_stories(
    client: httpx.AsyncClient,
    limit: int = 5,
    top_n: int = 40,
) -> list[dict[str, Any]]:
    """Fetch top Hacker News stories matching AI keywords."""
    if limit <= 0:
        return []

    try:
        resp = await client.get(HN_TOP_STORIES_URL)
        resp.raise_for_status()
        top_ids = resp.json()[:top_n]
    except Exception:
        return []

    item_responses = await asyncio.gather(
        *(client.get(HN_ITEM_URL.format(item_id=sid)) for sid in top_ids),
        return_exceptions=True,
    )

    stories: list[dict[str, Any]] = []
    for item_resp in item_responses:
        if isinstance(item_resp, Exception) or item_resp.status_code != 200:
            continue

        try:
            data = item_resp.json()
        except Exception:
            continue

        title = (data or {}).get("title") or ""
        url = (data or {}).get("url") or ""
        if not title or not url:
            continue

        if _AI_KEYWORD_RE.search(title):
            score = data.get("score", 0)
            stories.append(
                {
                    "source": "HackerNews",
                    "title": title.strip(),
                    "url": url.strip(),
                    "summary": f"Trending on HackerNews with {score} upvotes.",
                    "published_at": normalize_published_at(data.get("time")),
                    "category": "ai_news",
                }
            )
            if len(stories) >= limit:
                break

    return stories


@news_mcp.tool()
async def fetch_latest_ai_news(
    force_refresh: bool = False,
    max_items: int = 10,
) -> list[dict[str, Any]]:
    """Fetch trending AI news from cache or live RSS and Hacker News feeds."""
    if max_items <= 0:
        return []

    if not force_refresh:
        cached = await redis_cache.get_fast_cache(CACHE_KEY)
        if cached:
            return cached[:max_items]

    async with httpx.AsyncClient(timeout=12.0, follow_redirects=True) as client:
        rss_batches, hn_stories = await asyncio.gather(
            asyncio.gather(
                *(_fetch_rss_feed(client, name, url) for name, url in AI_RSS_FEEDS)
            ),
            _fetch_hn_ai_stories(client, limit=5),
        )

    raw_items: list[dict[str, Any]] = [
        item for batch in rss_batches for item in batch
    ]
    raw_items.extend(hn_stories)

    fresh_news = await filter_and_cache_unseen_items(
        CACHE_KEY,
        raw_items,
        ttl_seconds=CACHE_TTL_SECONDS,
        seen_namespace=PUBLISHED_NAMESPACE,
    )
    return fresh_news[:max_items]