import re
from typing import Any
from bs4 import BeautifulSoup
from cache.redis_client import redis_cache

_WHITESPACE_RE = re.compile(r"\s+")
_STRIP_TAGS = ("script", "style", "img", "iframe", "noscript")


def clean_html_to_text(raw_html: str | None, max_chars: int = 1200) -> str:
    """Strip HTML tags, noisy elements, and extra whitespace from feed text."""
    if not raw_html or max_chars <= 0:
        return ""

    soup = BeautifulSoup(raw_html, "html.parser")
    for tag in soup(_STRIP_TAGS):
        tag.decompose()

    text = _WHITESPACE_RE.sub(" ", soup.get_text(separator=" ", strip=True)).strip()
    return text[:max_chars]


async def filter_and_cache_unseen_items(
    cache_key: str,
    raw_items: list[dict[str, Any]],
    ttl_seconds: int = 3600,
) -> list[dict[str, Any]]:
    """Filter out previously seen URLs using Redis and cache newly seen items."""
    fresh_items: list[dict[str, Any]] = []
    seen_in_batch: set[str] = set()

    for item in raw_items:
        url = (item.get("url") or "").strip()
        if not url or url in seen_in_batch:
            continue

        seen_in_batch.add(url)
        # Note: if your redis_cache exposes a batch check or SADD-based check-and-mark,
        # prefer that to avoid N+1 round-trips and duplicate-processing races.
        if not await redis_cache.is_url_seen(url):
            fresh_items.append(item)

    if fresh_items:
        await redis_cache.set_fast_cache(
            cache_key, fresh_items, ttl_seconds=ttl_seconds
        )

    return fresh_items