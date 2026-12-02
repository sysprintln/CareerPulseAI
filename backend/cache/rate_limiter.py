import asyncio
import time
from typing import Tuple

import redis.asyncio as aioredis
from redis.exceptions import NoScriptError

from cache.redis_client import redis_cache
from config import settings

# Atomic Lua Script for Distributed Token Bucket Rate Limiting
TOKEN_BUCKET_LUA_SCRIPT = """
local key = KEYS[1]
local max_tokens = tonumber(ARGV[1])
local refill_rate = tonumber(ARGV[2]) -- tokens added per second
local now = tonumber(ARGV[3])
local requested = tonumber(ARGV[4])

local bucket = redis.call('HMGET', key, 'tokens', 'last_updated')
local tokens = tonumber(bucket[1])
local last_updated = tonumber(bucket[2])

if tokens == nil then
    tokens = max_tokens
    last_updated = now
else
    local elapsed = math.max(0, now - last_updated)
    tokens = math.min(max_tokens, tokens + (elapsed * refill_rate))
    last_updated = now
end

if tokens >= requested then
    tokens = tokens - requested
    redis.call('HMSET', key, 'tokens', tostring(tokens), 'last_updated', tostring(last_updated))
    redis.call('EXPIRE', key, 3600)
    return {1, tostring(tokens), "0"}
else
    local deficit = requested - tokens
    local wait_seconds = deficit / refill_rate
    redis.call('HMSET', key, 'tokens', tostring(tokens), 'last_updated', tostring(last_updated))
    redis.call('EXPIRE', key, 3600)
    return {0, tostring(tokens), tostring(wait_seconds)}
end
"""


class RedisTokenBucketRateLimiter:
    """
    Protects Free-Tier LLM APIs (Groq & Gemini) from HTTP 429 rate-limit errors.
    Uses an atomic Redis Lua script to track available tokens across workers.
    """

    def __init__(self, redis_client: aioredis.Redis = redis_cache.client) -> None:
        self.redis = redis_client
        self._lua_sha: str | None = None

    async def _ensure_script_loaded(self) -> str:
        if not self._lua_sha:
            self._lua_sha = await self.redis.script_load(TOKEN_BUCKET_LUA_SCRIPT)
        return self._lua_sha

    async def try_acquire(
        self,
        provider_name: str,
        max_requests_per_minute: int = 15,
        tokens_requested: int = 1,
    ) -> Tuple[bool, float, float]:
        """
        Attempts to acquire `tokens_requested` for `provider_name` (e.g. 'groq' or 'gemini').
        Returns: (allowed, remaining_tokens, wait_seconds)
        """
        if max_requests_per_minute <= 0:
            raise ValueError("max_requests_per_minute must be greater than 0.")
        if tokens_requested <= 0:
            raise ValueError("tokens_requested must be greater than 0.")

        sha = await self._ensure_script_loaded()
        key = f"ratelimit:bucket:{provider_name}"
        refill_rate_per_sec = max_requests_per_minute / 60.0
        now = time.time()

        try:
            result = await self.redis.evalsha(
                sha,
                1,
                key,
                max_requests_per_minute,
                refill_rate_per_sec,
                now,
                tokens_requested,
            )
        except NoScriptError:
            self._lua_sha = await self.redis.script_load(TOKEN_BUCKET_LUA_SCRIPT)
            result = await self.redis.evalsha(
                self._lua_sha,
                1,
                key,
                max_requests_per_minute,
                refill_rate_per_sec,
                now,
                tokens_requested,
            )

        allowed = bool(int(result[0]))
        remaining = float(result[1])
        wait_seconds = float(result[2])
        return allowed, remaining, wait_seconds

    async def wait_for_token(
        self,
        provider_name: str = "groq",
        max_requests_per_minute: int = settings.GROQ_RPM_LIMIT,
        tokens_requested: int = 1,
    ) -> float:
        """
        Blocks asynchronously until `tokens_requested` are available.
        Returns the remaining token count after acquisition.
        """
        while True:
            allowed, remaining, wait_seconds = await self.try_acquire(
                provider_name=provider_name,
                max_requests_per_minute=max_requests_per_minute,
                tokens_requested=tokens_requested,
            )
            if allowed:
                return remaining
            # Sleep for the exact refill window plus a 50ms buffer
            await asyncio.sleep(max(0.05, wait_seconds + 0.05))


# Singleton instance for LLM calls
rate_limiter = RedisTokenBucketRateLimiter()