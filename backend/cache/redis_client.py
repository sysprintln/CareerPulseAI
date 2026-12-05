import hashlib
import logging
from typing import Any, Dict, List, Optional

import orjson
import redis.asyncio as aioredis

from config import settings

logger = logging.getLogger(__name__)


class RedisCacheManager:
    """
    High-speed async Redis layer using Rust-backed `orjson` serialization.
    Handles scraper caching, URL deduplication, and active LangGraph thread mirroring.
    """

    SEEN_URLS_SET_KEY = "dedup:seen_urls"
    PENDING_THREADS_SET_KEY = "threads:pending_set"
    PENDING_THREAD_TTL_SECONDS = 86400 * 7  # 7 days
    AUTO_PILOT_SETTING_KEY = "settings:auto_pilot_enabled"
    MEME_TEMPLATE_ROTATION_KEY = "meme:template_rotation"

    def __init__(self, redis_url: str = settings.REDIS_URL) -> None:
        logger.info("Initializing Redis cache manager")
        self.pool = aioredis.ConnectionPool.from_url(
            redis_url,
            decode_responses=False,  # Keep raw bytes for fast orjson decoding
            max_connections=25,
        )
        self.client = aioredis.Redis(connection_pool=self.pool)

    # ------------------------------------------------------------------
    # 1. Generic Ultra-Fast JSON Cache (MCP Scrapers & API Responses)
    # ------------------------------------------------------------------
    async def set_fast_cache(
        self, key: str, data: Any, ttl_seconds: int = 3600
    ) -> bool:
        """Serializes Python dicts/lists via `orjson` and saves to Redis with TTL."""
        try:
            payload = orjson.dumps(data)
            return bool(await self.client.setex(key, ttl_seconds, payload))
        except Exception:
            logger.exception("Failed to set Redis cache entry | key=%s", key)
            raise

    async def get_fast_cache(self, key: str) -> Optional[Any]:
        """Fetches bytes from Redis and deserializes via `orjson` in <1ms."""
        try:
            raw_bytes = await self.client.get(key)
            if raw_bytes is None:
                return None
            return orjson.loads(raw_bytes)
        except Exception:
            logger.exception("Failed to read Redis cache entry | key=%s", key)
            raise

    async def delete_cache(self, key: str) -> int:
        """Deletes a cache entry by key."""
        try:
            return int(await self.client.delete(key))
        except Exception:
            logger.exception("Failed to delete Redis cache entry | key=%s", key)
            raise

    # ------------------------------------------------------------------
    # 2. Sub-Millisecond URL Deduplication (SHA-256 + Redis Sets)
    # ------------------------------------------------------------------
    @staticmethod
    def hash_url(url: str) -> str:
        normalized = url.strip().lower()
        return hashlib.sha256(normalized.encode("utf-8")).hexdigest()

    async def is_url_seen(self, url: str) -> bool:
        """O(1) check (<0.5ms) to verify if an article/job URL was already scraped."""
        url_hash = self.hash_url(url)
        try:
            return bool(await self.client.sismember(self.SEEN_URLS_SET_KEY, url_hash))
        except Exception:
            logger.exception("Failed to check URL deduplication | hash=%s", url_hash)
            raise

    async def mark_url_seen(self, url: str) -> str:
        """Marks a URL as seen in Redis and returns its SHA-256 hash."""
        url_hash = self.hash_url(url)
        try:
            await self.client.sadd(self.SEEN_URLS_SET_KEY, url_hash)
            return url_hash
        except Exception:
            logger.exception("Failed to mark URL as seen | hash=%s", url_hash)
            raise

    async def mark_url_seen_if_new(self, url: str) -> bool:
        """Atomically mark a source URL seen; return False when already seen."""
        url_hash = self.hash_url(url)
        try:
            return bool(await self.client.sadd(self.SEEN_URLS_SET_KEY, url_hash))
        except Exception:
            logger.exception("Failed to atomically mark URL as seen | hash=%s", url_hash)
            raise

    async def is_url_seen_in_namespace(self, url: str, namespace: str) -> bool:
        """Check whether a URL has a permanent marker in a namespace."""
        try:
            return bool(await self.client.exists(self._scoped_seen_key(url, namespace)))
        except Exception:
            logger.exception("Failed to check namespaced URL deduplication | namespace=%s", namespace)
            raise

    async def mark_url_seen_if_new_in_namespace(self, url: str, namespace: str) -> bool:
        """Atomically mark a URL permanently seen in a namespace."""
        try:
            return bool(await self.client.set(self._scoped_seen_key(url, namespace), "1", nx=True))
        except Exception:
            logger.exception("Failed to mark namespaced URL seen | namespace=%s", namespace)
            raise
    @staticmethod
    def _scoped_seen_key(url: str, namespace: str) -> str:
        return f"dedup:{namespace}:{RedisCacheManager.hash_url(url)}"

    async def is_url_seen_with_ttl(self, url: str, namespace: str) -> bool:
        """Check a namespace-scoped URL marker that expires automatically."""
        try:
            return bool(await self.client.exists(self._scoped_seen_key(url, namespace)))
        except Exception:
            logger.exception("Failed to check scoped URL deduplication | namespace=%s", namespace)
            raise

    async def mark_url_seen_if_new_with_ttl(
        self, url: str, namespace: str, ttl_seconds: int
    ) -> bool:
        """Atomically mark a scoped URL seen until its TTL expires."""
        try:
            return bool(
                await self.client.set(
                    self._scoped_seen_key(url, namespace), "1", ex=ttl_seconds, nx=True
                )
            )
        except Exception:
            logger.exception("Failed to mark scoped URL seen | namespace=%s", namespace)
            raise

    async def cache_pending_thread(
        self, thread_id: str, state_dict: Dict[str, Any]
    ) -> None:
        """
        Mirrors a paused LangGraph thread into Redis so the UI can load all
        pending review cards quickly without hitting PostgreSQL checkpoints.
        """
        thread_key = f"thread:pending:{thread_id}"
        pipe = self.client.pipeline()
        pipe.setex(
            thread_key, self.PENDING_THREAD_TTL_SECONDS, orjson.dumps(state_dict)
        )
        pipe.sadd(self.PENDING_THREADS_SET_KEY, thread_id.encode("utf-8"))
        try:
            await pipe.execute()
        except Exception:
            logger.exception("Failed to cache pending workflow | thread_id=%s", thread_id)
            raise

    async def get_all_pending_threads(self) -> List[Dict[str, Any]]:
        """Fetches all paused drafts waiting for human approval in a single MGET."""
        try:
            raw_thread_ids = await self.client.smembers(self.PENDING_THREADS_SET_KEY)
        except Exception:
            logger.exception("Failed to list pending workflow IDs")
            raise
        if not raw_thread_ids:
            return []

        thread_ids = [
            tid.decode("utf-8") if isinstance(tid, bytes) else str(tid)
            for tid in raw_thread_ids
        ]
        thread_keys = [f"thread:pending:{tid}" for tid in thread_ids]
        raw_states = await self.client.mget(thread_keys)

        results: List[Dict[str, Any]] = []
        stale_ids: List[bytes] = []

        for tid, raw in zip(thread_ids, raw_states):
            if raw:
                results.append(orjson.loads(raw))
            else:
                # Key expired or was evicted while ID remained in the tracking set
                stale_ids.append(tid.encode("utf-8"))

        if stale_ids:
            await self.client.srem(self.PENDING_THREADS_SET_KEY, *stale_ids)

        return results

    async def evict_pending_thread(self, thread_id: str) -> None:
        """Removes a thread from the pending UI cache once published or rejected."""
        pipe = self.client.pipeline()
        pipe.delete(f"thread:pending:{thread_id}")
        pipe.srem(self.PENDING_THREADS_SET_KEY, thread_id.encode("utf-8"))
        try:
            await pipe.execute()
        except Exception:
            logger.exception("Failed to evict pending workflow | thread_id=%s", thread_id)
            raise

    async def next_meme_template_id(self, template_ids: tuple[str, ...]) -> str:
        """Atomically rotate through IDs, using each once before repeating."""
        if not template_ids:
            raise ValueError("At least one meme template is required.")
        sequence = int(await self.client.incr(self.MEME_TEMPLATE_ROTATION_KEY))
        return template_ids[(sequence - 1) % len(template_ids)]
    async def get_auto_pilot_enabled(self) -> bool:
        """Read persistent auto-pilot setting; absent setting defaults to manual mode."""
        value = await self.client.get(self.AUTO_PILOT_SETTING_KEY)
        return value in (b"1", "1", b"true", "true")

    async def set_auto_pilot_enabled(self, enabled: bool) -> None:
        """Persist whether new generated drafts should auto-publish to LinkedIn."""
        await self.client.set(self.AUTO_PILOT_SETTING_KEY, "1" if enabled else "0")

    async def close(self) -> None:
        """Closes Redis client and disconnects the connection pool."""
        try:
            await self.client.aclose()
            await self.pool.disconnect()
            logger.info("Redis cache manager closed")
        except Exception:
            logger.exception("Failed to close Redis cache manager")
            raise


# Singleton instance for import across the backend
redis_cache = RedisCacheManager()
