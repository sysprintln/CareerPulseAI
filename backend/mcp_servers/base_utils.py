import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from bs4 import BeautifulSoup
from cache.redis_client import redis_cache

_WHITESPACE_RE = re.compile(r"\s+")
_STRIP_TAGS = ("script", "style", "img", "iframe", "noscript")
_TRACKING_PARAMS = {"fbclid", "gclid", "mc_cid", "mc_eid"}


def normalize_source_url(url: str | None) -> str:
    """Normalize source URLs for reliable duplicate detection."""
    if not url:
        return ""
    parts = urlsplit(url.strip())
    if not parts.scheme or not parts.netloc:
        return url.strip().rstrip("/").lower()

    hostname = (parts.hostname or "").lower()
    if hostname.startswith("www."):
        hostname = hostname[4:]
    netloc = hostname
    if parts.port and not (parts.scheme.lower() == "http" and parts.port == 80) and not (
        parts.scheme.lower() == "https" and parts.port == 443
    ):
        netloc = f"{netloc}:{parts.port}"

    query = urlencode(
        sorted(
            (key, value)
            for key, value in parse_qsl(parts.query, keep_blank_values=True)
            if not key.lower().startswith("utm_") and key.lower() not in _TRACKING_PARAMS
        )
    )
    path = parts.path.rstrip("/") or "/"
    return urlunsplit((parts.scheme.lower(), netloc, path, query, ""))


def normalize_published_at(value: Any) -> str:
    """Normalize RSS dates, ISO-8601 strings, and Unix timestamps to UTC."""
    if value is None or value == "":
        return ""
    try:
        if isinstance(value, (int, float)):
            parsed = datetime.fromtimestamp(value, tz=timezone.utc)
        elif isinstance(value, (tuple, list)) and len(value) >= 6:
            import calendar

            parsed = datetime.fromtimestamp(calendar.timegm(value), tz=timezone.utc)
        else:
            raw = str(value).strip()
            try:
                parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            except ValueError:
                parsed = parsedate_to_datetime(raw)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            parsed = parsed.astimezone(timezone.utc)
        return parsed.isoformat()
    except (TypeError, ValueError, OverflowError, OSError):
        return ""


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
    seen_namespace: str | None = None,
) -> list[dict[str, Any]]:
    """Return newest unique URLs not previously marked seen in Redis."""
    fresh_items: list[dict[str, Any]] = []
    seen_in_batch: set[str] = set()
    raw_items = sorted(
        raw_items,
        key=lambda item: normalize_published_at(item.get("published_at")),
        reverse=True,
    )

    for item in raw_items:
        url = (item.get("url") or "").strip()
        normalized_url = normalize_source_url(url)
        if not normalized_url or normalized_url in seen_in_batch:
            continue

        seen_in_batch.add(normalized_url)
        if seen_namespace:
            already_seen = await redis_cache.is_url_seen_in_namespace(normalized_url, seen_namespace)
        else:
            already_seen = await redis_cache.is_url_seen(normalized_url)
        if not already_seen:
            fresh_items.append(item)

    await redis_cache.set_fast_cache(cache_key, fresh_items, ttl_seconds=ttl_seconds)

    return fresh_items
