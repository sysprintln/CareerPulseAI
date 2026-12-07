import asyncio
import math
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from PIL import Image, ImageDraw

# Tests mock embeddings and avoid requiring the production ONNX dependency locally.
fastembed_stub = ModuleType("fastembed")
fastembed_stub.TextEmbedding = object
sys.modules.setdefault("fastembed", fastembed_stub)

from agents import graph as graph_module
from agents import meme_agent
from db import vector_store
from db.models import ContentCategory
from mcp_servers import base_utils, jobs_mcp, reddit_publisher
from services import tldr_service
from services.meme_catalog import MEME_TEMPLATE_IDS
from services.meme_editor import revise_meme_captions
from services.meme_service import _sanitize_caption_text, render_builtin_meme, render_template_meme
from services.post_processor import post_process_linkedin_text


class PostProcessingTests(unittest.TestCase):
    def test_empty_and_whitespace_inputs_return_empty(self):
        self.assertEqual(post_process_linkedin_text(""), "")
        self.assertEqual(post_process_linkedin_text("  \n  "), "")

    def test_removes_buzzwords_and_markdown_bold(self):
        text = "**In today's fast-paced world,** AI can help. Moreover, teams can ship."
        cleaned = post_process_linkedin_text(text)
        self.assertNotIn("**", cleaned)
        self.assertNotIn("In today's fast-paced world", cleaned)
        self.assertNotIn("Moreover", cleaned)
        self.assertIn("AI can help", cleaned)

    def test_caps_emojis_at_default_limit(self):
        cleaned = post_process_linkedin_text("AI 🚀⚡✨🔥💡 is moving")
        self.assertLessEqual(sum(1 for char in cleaned if ord(char) > 0x1F000), 3)

    def test_custom_emoji_limit_is_respected(self):
        cleaned = post_process_linkedin_text("A 🚀 B ⚡ C ✨", max_emojis=1)
        self.assertEqual(cleaned.count("🚀"), 1)
        self.assertNotIn("⚡", cleaned)
        self.assertNotIn("✨", cleaned)

    def test_normalizes_newlines_and_whitespace(self):
        cleaned = post_process_linkedin_text("  First\r\n\r\n\r\n  Second  ")
        self.assertEqual(cleaned, "First\n\nSecond")


class SourceUtilityTests(unittest.TestCase):
    def test_normalizes_tracking_parameters_host_and_fragment(self):
        result = base_utils.normalize_source_url(
            "HTTPS://WWW.Example.com/article/?utm_source=newsletter&b=2&a=1&gclid=x#part"
        )
        self.assertEqual(result, "https://example.com/article?a=1&b=2")

    def test_normalizes_default_ports_and_preserves_non_tracking_query(self):
        result = base_utils.normalize_source_url("http://Example.com:80/path/?id=3&fbclid=abc")
        self.assertEqual(result, "http://example.com/path?id=3")

    def test_handles_empty_and_relative_urls(self):
        self.assertEqual(base_utils.normalize_source_url(None), "")
        self.assertEqual(base_utils.normalize_source_url("/Local/Path/"), "/local/path")

    def test_normalizes_iso_rfc_and_epoch_dates_to_utc(self):
        iso = base_utils.normalize_published_at("2025-01-02T03:04:05+02:00")
        rfc = base_utils.normalize_published_at("Thu, 02 Jan 2025 01:04:05 GMT")
        epoch = base_utils.normalize_published_at(1735779845)
        self.assertEqual(iso, "2025-01-02T01:04:05+00:00")
        self.assertTrue(rfc.endswith("+00:00"))
        self.assertTrue(epoch.endswith("+00:00"))

    def test_invalid_dates_return_empty(self):
        self.assertEqual(base_utils.normalize_published_at("not a date"), "")
        self.assertEqual(base_utils.normalize_published_at(None), "")

    def test_clean_html_strips_noisy_tags_and_caps_length(self):
        html = "<p>Hello <b>world</b></p><script>alert(1)</script><style>.x{}</style>"
        self.assertEqual(base_utils.clean_html_to_text(html), "Hello world")
        self.assertEqual(len(base_utils.clean_html_to_text("x" * 20, max_chars=5)), 5)
        self.assertEqual(base_utils.clean_html_to_text("ignored", max_chars=0), "")

    def test_filter_cache_sorts_newest_and_deduplicates_in_batch(self):
        raw_items = [
            {"url": "https://example.com/old?utm_source=x", "published_at": "2024-01-01T00:00:00Z"},
            {"url": "https://example.com/new", "published_at": "2025-01-01T00:00:00Z"},
            {"url": "https://www.example.com/new/#fragment", "published_at": "2025-01-01T00:00:00Z"},
        ]
        with (
            patch.object(base_utils.redis_cache, "is_url_seen", new=AsyncMock(return_value=False)),
            patch.object(base_utils.redis_cache, "set_fast_cache", new=AsyncMock()) as set_cache,
        ):
            fresh = asyncio.run(base_utils.filter_and_cache_unseen_items("feeds", raw_items))
        self.assertEqual([item["published_at"] for item in fresh], ["2025-01-01T00:00:00Z", "2024-01-01T00:00:00Z"])
        set_cache.assert_awaited_once_with("feeds", fresh, ttl_seconds=3600)

    def test_filter_uses_requested_seen_namespace(self):
        items = [{"url": "https://example.com/story", "published_at": ""}]
        with (
            patch.object(base_utils.redis_cache, "is_url_seen_in_namespace", new=AsyncMock(return_value=False)) as seen,
            patch.object(base_utils.redis_cache, "set_fast_cache", new=AsyncMock()),
        ):
            result = asyncio.run(
                base_utils.filter_and_cache_unseen_items("cache", items, seen_namespace="jobs")
            )
        self.assertEqual(result, items)
        seen.assert_awaited_once_with("https://example.com/story", "jobs")


class JobFeedDedupTests(unittest.IsolatedAsyncioTestCase):
    async def test_job_keywords_include_data_science_and_data_scientist_roles(self):
        for title in ("Data Science Analyst", "Senior Data Scientist", "Machine Learning Scientist"):
            with self.subTest(title=title):
                self.assertRegex(title, jobs_mcp._AI_JOB_KEYWORD_RE)

    async def test_location_priority_and_pakistan_exclusion(self):
        locations = ["Gulf / UAE", "New York, United States", "Toronto, Canada", "Berlin, Europe", "Sydney, Australia", "Bengaluru, India"]
        ranks = [jobs_mcp._location_priority({"location": location}) for location in locations]
        self.assertEqual(ranks, [5, 4, 3, 2, 1, 0])
        self.assertEqual(jobs_mcp._location_priority({"location": "Pakistan, Remote"}), 999)
        self.assertEqual(jobs_mcp._location_priority({"location": "Remote worldwide", "remote": True}), 6)

    async def test_himalayas_keeps_ai_roles_for_india_and_drops_restricted_locations(self):
        payload = {
            "jobs": [
                {
                    "title": "Machine Learning Engineer",
                    "companyName": "India AI Co",
                    "locationRestrictions": ["India"],
                    "applicationLink": "https://jobs.example/india-ml",
                    "categories": ["Machine Learning"],
                    "pubDate": 1735779845,
                },
                {
                    "title": "AI Researcher",
                    "companyName": "US Co",
                    "locationRestrictions": ["United States"],
                    "applicationLink": "https://jobs.example/us-ai",
                    "categories": ["Research"],
                },
            ]
        }
        response = SimpleNamespace(raise_for_status=MagicMock(), json=MagicMock(return_value=payload))
        client = SimpleNamespace(get=AsyncMock(return_value=response))

        jobs = await jobs_mcp._fetch_himalayas_jobs(client)

        self.assertEqual(
            [job["url"] for job in jobs],
            ["https://jobs.example/india-ml", "https://jobs.example/us-ai"],
        )
        self.assertEqual(jobs[0]["source"], "Himalayas")
        self.assertEqual(jobs[0]["location"], "India")
        self.assertEqual(jobs[1]["location"], "United States")

    async def test_arbeitnow_matches_ai_title_or_tags_and_requires_eligible_location(self):
        payload = {
            "data": [
                {
                    "title": "AI Engineer",
                    "company_name": "Remote AI",
                    "location": "Remote worldwide",
                    "tags": ["AI"],
                    "url": "https://jobs.example/remote-ai",
                    "description": "Build products.",
                },
                {
                    "title": "Product Manager",
                    "company_name": "Berlin Co",
                    "location": "Berlin",
                    "tags": ["Product"],
                    "url": "https://jobs.example/berlin-product",
                    "description": "The company uses AI tools.",
                },
            ]
        }
        response = SimpleNamespace(raise_for_status=MagicMock(), json=MagicMock(return_value=payload))
        client = SimpleNamespace(get=AsyncMock(return_value=response))

        jobs = await jobs_mcp._fetch_arbeitnow_jobs(client)

        self.assertEqual([job["url"] for job in jobs], ["https://jobs.example/remote-ai"])
        self.assertEqual(jobs[0]["source"], "Arbeitnow")

    async def test_remote_jobs_are_selected_first_with_location_fallback(self):
        remote = {"url": "https://jobs.example/remote", "source": "Remotive", "title": "AI Engineer", "published_at": ""}
        local = {"url": "https://jobs.example/onsite", "source": "Other", "title": "ML Engineer", "published_at": "", "location": "New York"}
        client_context = MagicMock()
        client_context.__aenter__ = AsyncMock(return_value=object())
        client_context.__aexit__ = AsyncMock(return_value=False)
        with (
            patch.object(jobs_mcp.httpx, "AsyncClient", return_value=client_context),
            patch.object(jobs_mcp, "_fetch_remoteok_jobs", new=AsyncMock(return_value=[])),
            patch.object(jobs_mcp, "_fetch_wwr_jobs", new=AsyncMock(return_value=[])),
            patch.object(jobs_mcp, "_fetch_jobicy_jobs", new=AsyncMock(return_value=[])),
            patch.object(jobs_mcp, "_fetch_remotive_jobs", new=AsyncMock(return_value=[remote, local])),
            patch.object(jobs_mcp, "_fetch_himalayas_jobs", new=AsyncMock(return_value=[])),
            patch.object(jobs_mcp, "_fetch_arbeitnow_jobs", new=AsyncMock(return_value=[])),
            patch.object(jobs_mcp, "filter_and_cache_unseen_items", new=AsyncMock(side_effect=lambda _key, items, **_kwargs: items)),
        ):
            result = await jobs_mcp.fetch_ai_jobs(force_refresh=True)
        self.assertEqual([job["url"] for job in result], [remote["url"]])
        self.assertTrue(result[0]["remote"])

    async def test_location_unrestricted_fallback_when_no_remote_jobs(self):
        onsite = {"url": "https://jobs.example/onsite", "source": "Other", "title": "ML Engineer", "published_at": "", "location": "New York"}
        client_context = MagicMock()
        client_context.__aenter__ = AsyncMock(return_value=object())
        client_context.__aexit__ = AsyncMock(return_value=False)
        with (
            patch.object(jobs_mcp.httpx, "AsyncClient", return_value=client_context),
            patch.object(jobs_mcp, "_fetch_remoteok_jobs", new=AsyncMock(return_value=[])),
            patch.object(jobs_mcp, "_fetch_wwr_jobs", new=AsyncMock(return_value=[])),
            patch.object(jobs_mcp, "_fetch_jobicy_jobs", new=AsyncMock(return_value=[])),
            patch.object(jobs_mcp, "_fetch_remotive_jobs", new=AsyncMock(return_value=[onsite])),
            patch.object(jobs_mcp, "_fetch_himalayas_jobs", new=AsyncMock(return_value=[])),
            patch.object(jobs_mcp, "_fetch_arbeitnow_jobs", new=AsyncMock(return_value=[])),
            patch.object(jobs_mcp, "filter_and_cache_unseen_items", new=AsyncMock(side_effect=lambda _key, items, **_kwargs: items)),
        ):
            result = await jobs_mcp.fetch_ai_jobs(force_refresh=True)
        self.assertEqual([job["url"] for job in result], [onsite["url"]])
        self.assertFalse(result[0]["remote"])

    async def test_visa_sponsorship_is_explicitly_classified(self):
        confirmed = jobs_mcp._annotate_job({"source": "Other", "title": "AI Engineer", "summary": "Visa sponsorship available."})
        denied = jobs_mcp._annotate_job({"source": "Other", "title": "AI Engineer", "summary": "We do not sponsor visas."})
        unknown = jobs_mcp._annotate_job({"source": "Other", "title": "AI Engineer", "summary": "Role details."})
        self.assertEqual(confirmed["visa_sponsorship"], "yes")
        self.assertEqual(denied["visa_sponsorship"], "no")
        self.assertEqual(unknown["visa_sponsorship"], "not stated")

    async def test_fetch_skips_jobs_already_marked_by_workflow(self):
        job = {"url": "https://jobs.example/role", "title": "AI Engineer", "published_at": ""}
        client_context = MagicMock()
        client_context.__aenter__ = AsyncMock(return_value=object())
        client_context.__aexit__ = AsyncMock(return_value=False)
        with (
            patch.object(jobs_mcp.httpx, "AsyncClient", return_value=client_context),
            patch.object(jobs_mcp, "_fetch_remoteok_jobs", new=AsyncMock(return_value=[job])),
            patch.object(jobs_mcp, "_fetch_wwr_jobs", new=AsyncMock(return_value=[])),
            patch.object(jobs_mcp, "_fetch_jobicy_jobs", new=AsyncMock(return_value=[])),
            patch.object(jobs_mcp, "_fetch_remotive_jobs", new=AsyncMock(return_value=[])),
            patch.object(jobs_mcp, "_fetch_himalayas_jobs", new=AsyncMock(return_value=[])),
            patch.object(jobs_mcp, "_fetch_arbeitnow_jobs", new=AsyncMock(return_value=[])),
            patch.object(jobs_mcp.redis_cache, "is_url_seen", new=AsyncMock(return_value=True)) as seen,
            patch.object(jobs_mcp.redis_cache, "set_fast_cache", new=AsyncMock()),
            patch.object(jobs_mcp.redis_cache, "is_url_seen_in_namespace", new=AsyncMock(return_value=False)) as namespace_seen,
        ):
            result = await jobs_mcp.fetch_ai_jobs(force_refresh=True)
        self.assertEqual(result, [])
        seen.assert_awaited_once_with(job["url"])
        namespace_seen.assert_not_awaited()


class EmbeddingUtilityTests(unittest.TestCase):
    def test_l2_normalizes_vectors_and_leaves_zero_vector(self):
        self.assertEqual(vector_store._normalize_l2([3.0, 4.0]), [0.6, 0.8])
        self.assertEqual(vector_store._normalize_l2([0.0, 0.0]), [0.0, 0.0])

    def test_get_embedding_returns_normalized_384_dimensions(self):
        vector = SimpleNamespace(tolist=lambda: [3.0, 4.0] + [0.0] * 382)
        model = SimpleNamespace(embed=lambda texts: iter([vector]))
        with (
            patch.object(vector_store, "get_embedding_model", return_value=model),
            patch.object(vector_store.settings, "EMBEDDING_DIM", 384),
        ):
            vector = vector_store.get_embedding("sample")
        self.assertEqual(len(vector), 384)
        self.assertAlmostEqual(math.sqrt(sum(value * value for value in vector)), 1.0)

    def test_get_embedding_rejects_wrong_vector_dimension(self):
        vector = SimpleNamespace(tolist=lambda: [1.0, 2.0])
        model = SimpleNamespace(embed=lambda texts: iter([vector]))
        with (
            patch.object(vector_store, "get_embedding_model", return_value=model),
            patch.object(vector_store.settings, "EMBEDDING_DIM", 384),
            self.assertRaisesRegex(ValueError, "expected 384"),
        ):
            vector_store.get_embedding("sample")

    def test_style_search_skips_empty_query(self):
        with patch.object(vector_store, "get_embedding") as embed:
            self.assertEqual(vector_store.get_style_examples(None, None, "  "), [])
        embed.assert_not_called()


class MemeRenderingTests(unittest.TestCase):
    def test_meme_caption_removes_unsupported_glyphs_and_normalizes_spacing(self):
        cleaned = _sanitize_caption_text("AI  \u2612  agents\u00a0meet — deploy \ud83d\ude80")
        self.assertEqual(cleaned, "AI agents meet - deploy")
        self.assertNotIn("\u2612", cleaned)
        self.assertNotIn("\ud83d\ude80", cleaned)

    def test_catalog_contains_twenty_unique_templates(self):
        self.assertEqual(len(MEME_TEMPLATE_IDS), 20)
        self.assertEqual(len(set(MEME_TEMPLATE_IDS)), 20)

    def test_every_builtin_template_renders_a_distinct_social_image(self):
        with tempfile.TemporaryDirectory() as directory:
            image_signatures = set()
            for template_id in MEME_TEMPLATE_IDS:
                output_path = Path(directory) / f"{template_id}.png"
                rendered = render_builtin_meme(
                    str(output_path), template_id, "AI DEMO LOOKS GREAT", "PRODUCTION HAS OTHER PLANS"
                )
                with Image.open(rendered) as image:
                    self.assertEqual(image.size, (1080, 1080))
                    self.assertEqual(image.format, "PNG")
                    image_signatures.add(image.convert("RGB").resize((32, 32)).tobytes())
            self.assertEqual(len(image_signatures), 20)

    def test_builtin_renderer_rejects_unknown_template_id(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, "Unknown meme template"):
                render_builtin_meme(str(Path(directory) / "invalid.png"), "invalid", "TOP", "BOTTOM")

    def test_renders_captioned_template_png(self):
        with tempfile.TemporaryDirectory() as directory:
            template_path = Path(directory) / "template.png"
            output_path = Path(directory) / "output.png"
            image = Image.new("RGB", (400, 400), "white")
            draw = ImageDraw.Draw(image)
            for x in range(0, 400, 20):
                draw.line((x, 0, x, 399), fill=(x % 255, 80, 160), width=3)
            image.save(template_path)

            rendered = render_template_meme(
                str(template_path),
                str(output_path),
                [{"label": "top", "x": 20, "y": 20, "w": 360, "h": 140}],
                ["TEST CAPTION"],
            )
            self.assertTrue(Path(rendered).is_file())
            with Image.open(rendered) as result:
                self.assertEqual(result.format, "PNG")
                self.assertEqual(result.size, (400, 400))

    def test_missing_template_raises_clear_file_error(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(FileNotFoundError, "Blank template"):
                render_template_meme(
                    str(Path(directory) / "missing.png"),
                    str(Path(directory) / "output.png"),
                    [],
                    [],
                )

    def test_builtin_template_can_be_revised_without_database_registration(self):
        query = SimpleNamespace(filter_by=MagicMock(return_value=SimpleNamespace(first=MagicMock(return_value=None))))
        db = MagicMock()
        db.__enter__.return_value = db
        db.__exit__.return_value = False
        db.query.return_value = query
        with (
            patch("services.meme_editor.SessionLocal", return_value=db),
            patch("services.meme_editor.GENERATED_MEMES_DIR", Path(tempfile.gettempdir()) / "meme-editor-test"),
            patch("services.meme_editor.render_builtin_meme", return_value="assets/memes/generated/rev_test.png") as render,
        ):
            result = revise_meme_captions("trade_offer", "TOP", "BOTTOM")
        render.assert_called_once()
        self.assertEqual(render.call_args.kwargs["template_id"], "trade_offer")
        self.assertEqual(result["web_url"], "/static/memes/generated/rev_test.png")

    def test_unknown_unregistered_template_still_fails(self):
        query = SimpleNamespace(filter_by=MagicMock(return_value=SimpleNamespace(first=MagicMock(return_value=None))))
        db = MagicMock()
        db.__enter__.return_value = db
        db.__exit__.return_value = False
        db.query.return_value = query
        with patch("services.meme_editor.SessionLocal", return_value=db):
            with self.assertRaisesRegex(FileNotFoundError, "not registered"):
                revise_meme_captions("not_a_template", "TOP", "BOTTOM")


class PublishNodeTests(unittest.IsolatedAsyncioTestCase):
    async def run_publish(self, state, linkedin_result=None, reddit_result=None, linkedin_error=None, reddit_error=None):
        cache = SimpleNamespace(evict_pending_thread=AsyncMock())
        linkedin = AsyncMock(return_value=linkedin_result or {"linkedin_urn": "urn:li:share:1"})
        if linkedin_error:
            linkedin.side_effect = linkedin_error
        reddit = AsyncMock(return_value=reddit_result or {"url": "https://reddit.example/post/1"})
        if reddit_error:
            reddit.side_effect = reddit_error

        with (
            patch.object(graph_module, "redis_cache", cache),
            patch.object(graph_module, "publish_linkedin_post", linkedin),
            patch("mcp_servers.reddit_publisher.publish_reddit_post", reddit),
            patch.object(graph_module.asyncio, "to_thread", new=AsyncMock(return_value=None)),
        ):
            result = await graph_module.publish_node(state)
        return result, linkedin, reddit, cache

    async def test_publishes_linkedin_only(self):
        result, linkedin, reddit, cache = await self.run_publish(
            {"thread_id": "t1", "draft_text": "post", "publish_linkedin": True, "publish_reddit": False}
        )
        self.assertIn("linkedin", result["platform_results"])
        linkedin.assert_awaited_once()
        reddit.assert_not_awaited()
        cache.evict_pending_thread.assert_awaited_once_with("t1")

    async def test_publishes_reddit_only(self):
        result, linkedin, reddit, _ = await self.run_publish(
            {"thread_id": "t2", "draft_text": "post", "source_title": "title", "publish_linkedin": False, "publish_reddit": True}
        )
        self.assertIn("reddit", result["platform_results"])
        linkedin.assert_not_awaited()
        reddit.assert_awaited_once_with(title="title", body="post")

    async def test_publishes_both_selected_platforms(self):
        result, linkedin, reddit, _ = await self.run_publish(
            {"thread_id": "t3", "draft_text": "post", "publish_linkedin": True, "publish_reddit": True}
        )
        self.assertEqual(set(result["platform_results"]), {"linkedin", "reddit"})
        linkedin.assert_awaited_once()
        reddit.assert_awaited_once()

    async def test_raises_when_every_selected_platform_fails(self):
        with self.assertRaisesRegex(RuntimeError, "every selected platform"):
            await self.run_publish(
                {"thread_id": "t4", "draft_text": "post", "publish_linkedin": True, "publish_reddit": True},
                linkedin_error=RuntimeError("LinkedIn unavailable"),
                reddit_error=RuntimeError("Reddit unavailable"),
            )


class TldrServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_existing_source_skips_llm_and_embedding(self):
        existing = SimpleNamespace(tldr_summary="cached summary")
        query = SimpleNamespace(
            filter=MagicMock(return_value=SimpleNamespace(first=MagicMock(return_value=existing)))
        )
        db = SimpleNamespace(query=MagicMock(return_value=query))
        with patch.object(tldr_service.redis_cache, "hash_url", return_value="hash"), patch.object(
            tldr_service, "get_llm_factory"
        ) as llm_factory, patch.object(tldr_service, "get_embedding") as embed:
            result = await tldr_service.generate_tldr_and_check_db(
                db, "https://example.com", "title", "raw", ContentCategory.AI_NEWS
            )
        self.assertIs(result, existing)
        llm_factory.assert_not_called()
        embed.assert_not_called()

    async def test_empty_llm_summary_fails_without_embedding(self):
        query = SimpleNamespace(
            filter=MagicMock(return_value=SimpleNamespace(first=MagicMock(return_value=None)))
        )
        db = SimpleNamespace(query=MagicMock(return_value=query))
        llm = SimpleNamespace(ainvoke=AsyncMock(return_value=SimpleNamespace(content="  ")))
        with patch.object(tldr_service.redis_cache, "hash_url", return_value="hash"), patch.object(
            tldr_service, "get_llm_factory", return_value=llm
        ), patch.object(tldr_service, "get_embedding") as embed:
            with self.assertRaisesRegex(ValueError, "empty TL;DR"):
                await tldr_service.generate_tldr_and_check_db(
                    db, "https://example.com", "title", "raw", ContentCategory.AI_NEWS
                )
        embed.assert_not_called()

    async def test_new_summary_is_embedded_and_committed(self):
        query = SimpleNamespace(
            filter=MagicMock(return_value=SimpleNamespace(first=MagicMock(return_value=None)))
        )
        db = SimpleNamespace(
            query=MagicMock(return_value=query),
            add=MagicMock(),
            commit=MagicMock(),
            refresh=MagicMock(),
        )
        llm = SimpleNamespace(ainvoke=AsyncMock(return_value=SimpleNamespace(content="summary text")))
        with patch.object(tldr_service.redis_cache, "hash_url", return_value="hash"), patch.object(
            tldr_service, "get_llm_factory", return_value=llm
        ), patch.object(tldr_service, "get_embedding", return_value=[0.0] * 384) as embed:
            result = await tldr_service.generate_tldr_and_check_db(
                db, "https://example.com", "title", "raw", ContentCategory.AI_NEWS
            )
        self.assertEqual(result.tldr_summary, "summary text")
        self.assertEqual(result.embedding, [0.0] * 384)
        db.add.assert_called_once_with(result)
        db.commit.assert_called_once()
        db.refresh.assert_called_once_with(result)
        embed.assert_called_once_with("summary text")


class MemeConceptTests(unittest.IsolatedAsyncioTestCase):
    async def test_invalid_model_template_retries_then_uses_valid_local_fallback(self):
        llm = SimpleNamespace(
            ainvoke=AsyncMock(
                side_effect=[
                    SimpleNamespace(content='{"mode":"template","template_id":"missing","top_text":"x","bottom_text":"y","linkedin_caption":"z"}'),
                    SimpleNamespace(content='not json'),
                ]
            )
        )
        with patch.object(meme_agent, "get_llm_factory", return_value=llm):
            result = await meme_agent.generate_meme_concept("A source summary", "tech_meme")
        self.assertEqual(result["template_id"], "two_buttons")
        self.assertIn(result["template_id"], MEME_TEMPLATE_IDS)
        self.assertEqual(llm.ainvoke.await_count, 2)

    async def test_empty_source_summary_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "must not be empty"):
            await meme_agent.generate_meme_concept("  ", "tech_meme")


class MemeWorkflowTests(unittest.IsolatedAsyncioTestCase):
    def test_missing_database_template_uses_requested_builtin_template(self):
        fake_query = SimpleNamespace(filter_by=MagicMock(return_value=SimpleNamespace(first=MagicMock(return_value=None))))
        fake_db = MagicMock()
        fake_db.__enter__.return_value = fake_db
        fake_db.__exit__.return_value = False
        fake_db.query.return_value = fake_query
        with (
            patch.object(graph_module, "SessionLocal", return_value=fake_db),
            patch.object(graph_module, "render_builtin_meme") as builtin,
        ):
            graph_module._render_local_template_sync(
                "merge_conflict", "memes/out.png", "MY BRANCH", "MAIN BRANCH"
            )
        builtin.assert_called_once_with("memes/out.png", "merge_conflict", "MY BRANCH", "MAIN BRANCH")

    async def test_generation_selects_rotated_id_and_returns_meme_metadata(self):
        state = {
            "thread_id": "thread-1",
            "category": "tech_meme",
            "source_tldr": "source facts",
            "draft_text": "initial draft",
        }
        concept = {
            "mode": "template",
            "template_id": "drake_hotline",
            "top_text": "OLD WAY",
            "bottom_text": "NEW WAY",
            "linkedin_caption": "A better caption",
        }
        with (
            patch.object(graph_module, "generate_meme_concept", new=AsyncMock(return_value=concept)),
            patch.object(graph_module.redis_cache, "next_meme_template_id", new=AsyncMock(return_value="merge_conflict")) as rotate,
            patch.object(graph_module.asyncio, "to_thread", new=AsyncMock(return_value=None)) as render,
            patch.object(graph_module, "post_process_linkedin_text", side_effect=lambda value: value),
        ):
            result = await graph_module.generate_meme_node(state)
        rotate.assert_awaited_once_with(MEME_TEMPLATE_IDS)
        self.assertEqual(result["meme_template_id"], "merge_conflict")
        self.assertEqual(result["draft_text"], "A better caption")
        self.assertEqual(render.await_args.args[0], graph_module._render_local_template_sync)
        self.assertEqual(render.await_args.args[1:4], ("merge_conflict", result["meme_local_path"], "OLD WAY"))


class MemeRotationTests(unittest.IsolatedAsyncioTestCase):
    async def test_rotation_uses_each_template_once_then_cycles(self):
        from cache.redis_client import RedisCacheManager

        cache = object.__new__(RedisCacheManager)
        cache.client = SimpleNamespace(incr=AsyncMock(side_effect=range(1, 42)))
        selections = [await cache.next_meme_template_id(MEME_TEMPLATE_IDS) for _ in range(41)]
        self.assertEqual(selections[:20], list(MEME_TEMPLATE_IDS))
        self.assertEqual(selections[20:40], list(MEME_TEMPLATE_IDS))
        self.assertEqual(selections[40], MEME_TEMPLATE_IDS[0])
        self.assertEqual(cache.client.incr.await_count, 41)


class RedditPublisherValidationTests(unittest.IsolatedAsyncioTestCase):
    async def test_missing_credentials_fail_before_network_call(self):
        with (
            patch.object(reddit_publisher.settings, "DEVVIT_REDDIT_ENDPOINT", ""),
            patch.object(reddit_publisher.settings, "DEVVIT_REDDIT_MANAGED_TOKEN", ""),
            patch.object(reddit_publisher.settings, "REDDIT_SUBREDDIT", ""),
            patch("mcp_servers.reddit_publisher.httpx.AsyncClient") as client,
        ):
            with self.assertRaisesRegex(RuntimeError, "needs DEVVIT_REDDIT_ENDPOINT"):
                await reddit_publisher.publish_reddit_post("title", "body")
        client.assert_not_called()

    async def test_non_https_endpoint_fails_before_network_call(self):
        with (
            patch.object(reddit_publisher.settings, "DEVVIT_REDDIT_ENDPOINT", "http://devvit-external.devvit.net"),
            patch.object(reddit_publisher.settings, "DEVVIT_REDDIT_MANAGED_TOKEN", "token"),
            patch.object(reddit_publisher.settings, "REDDIT_SUBREDDIT", "test"),
            patch("mcp_servers.reddit_publisher.httpx.AsyncClient") as client,
        ):
            with self.assertRaisesRegex(RuntimeError, "must use HTTPS"):
                await reddit_publisher.publish_reddit_post("title", "body")
        client.assert_not_called()

    async def test_reddit_post_success_returns_published_url(self):
        response = SimpleNamespace(raise_for_status=MagicMock(), json=lambda: {"url": "https://reddit.example/post/1"})
        client_instance = SimpleNamespace(post=AsyncMock(return_value=response))
        client_context = MagicMock()
        client_context.__aenter__ = AsyncMock(return_value=client_instance)
        client_context.__aexit__ = AsyncMock(return_value=False)
        with (
            patch.object(reddit_publisher.settings, "DEVVIT_REDDIT_ENDPOINT", "https://app-external.devvit.net/post"),
            patch.object(reddit_publisher.settings, "DEVVIT_REDDIT_MANAGED_TOKEN", "managed-token"),
            patch.object(reddit_publisher.settings, "REDDIT_SUBREDDIT", "r/test"),
            patch("mcp_servers.reddit_publisher.httpx.AsyncClient", return_value=client_context),
        ):
            result = await reddit_publisher.publish_reddit_post("A" * 350, "body")
        self.assertEqual(result, {"status": "published", "url": "https://reddit.example/post/1"})
        payload = client_instance.post.await_args.kwargs["json"]
        self.assertEqual(len(payload["title"]), 300)
        self.assertEqual(payload["subreddit"], "test")

    async def test_reddit_error_payload_or_missing_url_fails(self):
        for payload, expected in (({"error": "rejected"}, "publish failed"), ({}, "did not include")):
            response = SimpleNamespace(raise_for_status=MagicMock(), json=lambda payload=payload: payload)
            client_instance = SimpleNamespace(post=AsyncMock(return_value=response))
            client_context = MagicMock()
            client_context.__aenter__ = AsyncMock(return_value=client_instance)
            client_context.__aexit__ = AsyncMock(return_value=False)
            with self.subTest(payload=payload), patch.object(reddit_publisher.settings, "DEVVIT_REDDIT_ENDPOINT", "https://app-external.devvit.net/post"), patch.object(reddit_publisher.settings, "DEVVIT_REDDIT_MANAGED_TOKEN", "managed-token"), patch.object(reddit_publisher.settings, "REDDIT_SUBREDDIT", "test"), patch("mcp_servers.reddit_publisher.httpx.AsyncClient", return_value=client_context):
                with self.assertRaisesRegex(RuntimeError, expected):
                    await reddit_publisher.publish_reddit_post("title", "body")


if __name__ == "__main__":
    unittest.main()
