import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse
from unittest.mock import AsyncMock, MagicMock, patch

from mcp_servers import news_mcp


class TrendingNewsCacheTests(unittest.IsolatedAsyncioTestCase):
    async def test_returns_cached_topic_results_without_fetching_news(self):
        cached_items = [{
            "title": "Cached topic story",
            "published_at": datetime.now(timezone.utc).isoformat(),
        }]
        with (
            patch.object(
                news_mcp.redis_cache,
                "get_fast_cache",
                new=AsyncMock(return_value=cached_items),
            ) as get_cache,
            patch.object(news_mcp.httpx, "AsyncClient") as http_client,
        ):
            result = await news_mcp.search_topic_news(
                "AI agents", max_items=30, timeframe="3h"
            )

        self.assertEqual(result, cached_items)
        get_cache.assert_awaited_once_with("cache:mcp:trending:ai agents:3h:30")
        http_client.assert_not_called()

    async def test_force_refresh_deletes_cache_then_fetches_and_sets_ttl(self):
        response = SimpleNamespace(
            text="feed", raise_for_status=MagicMock()
        )
        client = MagicMock()
        client.get = AsyncMock(return_value=response)
        client.__aenter__ = AsyncMock(return_value=client)
        client.__aexit__ = AsyncMock(return_value=False)
        entry = {
            "title": "Fresh AI agents story",
            "link": "https://example.com/story",
            "summary": "<p>Fresh update</p>",
            "published_parsed": None,
            "updated_parsed": None,
            "published": datetime.now(timezone.utc).isoformat(),
            "updated": "",
        }
        with (
            patch.object(
                news_mcp.redis_cache, "delete_cache", new=AsyncMock()
            ) as delete_cache,
            patch.object(
                news_mcp.redis_cache, "get_fast_cache", new=AsyncMock()
            ) as get_cache,
            patch.object(
                news_mcp.redis_cache, "set_fast_cache", new=AsyncMock()
            ) as set_cache,
            patch.object(news_mcp.httpx, "AsyncClient", return_value=client) as http_client,
            patch.object(
                news_mcp.feedparser,
                "parse",
                return_value=SimpleNamespace(entries=[entry]),
            ),
        ):
            result = await news_mcp.search_topic_news(
                "AI agents", max_items=30, timeframe="3h", force_refresh=True
            )

        key = "cache:mcp:trending:ai agents:3h:30"
        delete_cache.assert_awaited_once_with(key)
        get_cache.assert_not_awaited()
        query = parse_qs(urlparse(client.get.await_args.args[0]).query)
        self.assertIn("when:3h", query["q"][0])
        set_cache.assert_awaited_once()
        self.assertEqual(set_cache.await_args.args[0], key)
        self.assertEqual(
            set_cache.await_args.kwargs["ttl_seconds"],
            news_mcp.TRENDING_CACHE_TTL_SECONDS,
        )
        self.assertEqual(result[0]["title"], "Fresh AI agents story")
        http_client.assert_called_once()

    def test_rejects_removed_30_minute_timeframe(self):
        self.assertNotIn("30m", news_mcp.TRENDING_TIME_FILTERS)
        self.assertNotIn("30m", news_mcp.TRENDING_TIME_DELTAS)

    def test_filters_out_stories_outside_selected_window(self):
        now = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
        stories = [
            {"title": "Recent", "published_at": (now - timedelta(minutes=10)).isoformat()},
            {"title": "Too old", "published_at": (now - timedelta(hours=4)).isoformat()},
            {"title": "Unknown date", "published_at": ""},
        ]

        result = news_mcp._filter_items_to_timeframe(stories, "3h", now=now)

        self.assertEqual([story["title"] for story in result], ["Recent"])

    def test_timeframe_filters_cover_requested_ranges(self):
        self.assertEqual(
            news_mcp.TRENDING_TIME_FILTERS,
            {"3h": "3h", "6h": "6h", "12h": "12h", "24h": "1d"},
        )

    async def test_cache_key_is_separate_for_timeframe(self):
        with patch.object(
            news_mcp.redis_cache,
            "get_fast_cache",
            new=AsyncMock(return_value=[]),
        ) as get_cache:
            await news_mcp.search_topic_news("OpenAI", timeframe="24h")

        get_cache.assert_awaited_once_with("cache:mcp:trending:openai:24h:12")


if __name__ == "__main__":
    unittest.main()
