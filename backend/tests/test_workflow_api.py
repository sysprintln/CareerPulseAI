import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi import HTTPException
from starlette.requests import Request
from starlette import status

# API route tests mock workflow, cache, and DB boundaries; no embedding model is run.
fastembed_stub = ModuleType("fastembed")
fastembed_stub.TextEmbedding = object
sys.modules.setdefault("fastembed", fastembed_stub)

import main


class AuthenticationMiddlewareTests(unittest.IsolatedAsyncioTestCase):
    def make_request(self, path="/api/settings/auto-pilot", method="GET", cookies=None):
        headers = []
        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": method,
            "scheme": "http",
            "path": path,
            "raw_path": path.encode(),
            "query_string": b"",
            "headers": headers,
            "client": ("127.0.0.1", 1234),
            "server": ("testserver", 80),
        }
        request = Request(scope)
        request._cookies = cookies or {}
        return request

    async def test_protected_route_rejects_missing_session(self):
        call_next = AsyncMock()
        response = await main.require_google_session(
            self.make_request(cookies={}), call_next
        )
        self.assertEqual(response.status_code, 401)
        call_next.assert_not_awaited()

    async def test_protected_route_rejects_expired_session(self):
        call_next = AsyncMock()
        with patch.object(main.redis_cache, "get_fast_cache", new=AsyncMock(return_value=None)):
            response = await main.require_google_session(
                self.make_request(cookies={main.GOOGLE_SESSION_COOKIE: "expired"}), call_next
            )
        self.assertEqual(response.status_code, 401)
        call_next.assert_not_awaited()

    async def test_valid_session_allows_protected_route_and_sets_user_email(self):
        call_next = AsyncMock(return_value=SimpleNamespace(status_code=200))
        request = self.make_request(cookies={main.GOOGLE_SESSION_COOKIE: "valid"})
        with patch.object(main.redis_cache, "get_fast_cache", new=AsyncMock(return_value="user@example.com")):
            response = await main.require_google_session(request, call_next)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(request.state.user_email, "user@example.com")
        call_next.assert_awaited_once_with(request)

    async def test_options_preflight_bypasses_session_lookup(self):
        call_next = AsyncMock(return_value=SimpleNamespace(status_code=204))
        with patch.object(main.redis_cache, "get_fast_cache", new=AsyncMock()) as lookup:
            response = await main.require_google_session(
                self.make_request(method="OPTIONS", cookies={}), call_next
            )
        self.assertEqual(response.status_code, 204)
        lookup.assert_not_awaited()


class PendingAndFeedbackApiTests(unittest.IsolatedAsyncioTestCase):
    async def test_pending_drafts_are_sorted_newest_first(self):
        drafts = [
            {"thread_id": "older", "created_at": "2025-01-01T00:00:00Z"},
            {"thread_id": "newer", "created_at": "2025-02-01T00:00:00Z"},
        ]
        with patch.object(main.redis_cache, "get_all_pending_threads", new=AsyncMock(return_value=drafts)):
            response = await main.list_pending_drafts()
        self.assertEqual(response["count"], 2)
        self.assertEqual([draft["thread_id"] for draft in response["drafts"]], ["newer", "older"])

    async def test_feedback_resumes_existing_thread_and_returns_updated_draft(self):
        pending = {"thread_id": "thread-1"}
        graph = SimpleNamespace(ainvoke=AsyncMock())
        with (
            patch.object(main.redis_cache, "get_fast_cache", new=AsyncMock(side_effect=[pending, pending])),
            patch.object(main, "get_compiled_graph", new=AsyncMock(return_value=graph)),
        ):
            response = await main.submit_human_feedback("thread-1", main.FeedbackRequest(feedback="Rewrite hook"))
        self.assertEqual(response["draft"], pending)
        command = graph.ainvoke.await_args.args[0]
        self.assertEqual(command.resume, {"action": "revise", "feedback": "Rewrite hook"})

    async def test_feedback_missing_thread_returns_404(self):
        with patch.object(main.redis_cache, "get_fast_cache", new=AsyncMock(return_value=None)):
            with self.assertRaises(HTTPException) as raised:
                await main.submit_human_feedback("missing", main.FeedbackRequest(feedback="revise"))
        self.assertEqual(raised.exception.status_code, status.HTTP_404_NOT_FOUND)


class ApprovalAndDeletionApiTests(unittest.IsolatedAsyncioTestCase):
    async def test_approval_requires_at_least_one_destination(self):
        with patch.object(main.redis_cache, "get_fast_cache", new=AsyncMock(return_value={"thread_id": "t"})):
            with self.assertRaises(HTTPException) as raised:
                await main.approve_and_publish(
                    "t",
                    main.ApproveRequest(publish_linkedin=False, publish_reddit=False),
                )
        self.assertEqual(raised.exception.status_code, status.HTTP_400_BAD_REQUEST)

    async def test_approval_resumes_workflow_with_selected_platforms_and_manual_text(self):
        pending = {"thread_id": "t", "upload_media_path": "/uploads/a.png", "upload_media_type": "image"}
        graph = SimpleNamespace(ainvoke=AsyncMock(return_value={
            "status": "published",
            "linkedin_urn": "urn:li:share:1",
            "platform_results": {"linkedin": {"linkedin_urn": "urn:li:share:1"}},
        }))
        with (
            patch.object(main.redis_cache, "get_fast_cache", new=AsyncMock(return_value=pending)),
            patch.object(main, "get_compiled_graph", new=AsyncMock(return_value=graph)),
        ):
            response = await main.approve_and_publish(
                "t",
                main.ApproveRequest(manual_text="Edited copy", publish_linkedin=True, publish_reddit=False),
            )
        resume = graph.ainvoke.await_args.args[0].resume
        self.assertEqual(resume["manual_text"], "Edited copy")
        self.assertEqual(resume["media_path"], "/uploads/a.png")
        self.assertTrue(resume["publish_linkedin"])
        self.assertFalse(resume["publish_reddit"])
        self.assertEqual(response["status"], "published")

    async def test_delete_missing_thread_returns_404(self):
        with patch.object(main.redis_cache, "get_fast_cache", new=AsyncMock(return_value=None)):
            with self.assertRaises(HTTPException) as raised:
                await main.delete_pending_draft("missing", db=object())
        self.assertEqual(raised.exception.status_code, status.HTTP_404_NOT_FOUND)

    async def test_delete_existing_thread_evicts_cache_and_database_row(self):
        db = object()
        with (
            patch.object(main.redis_cache, "get_fast_cache", new=AsyncMock(return_value={"thread_id": "t"})),
            patch.object(main.redis_cache, "evict_pending_thread", new=AsyncMock()) as evict,
            patch.object(main.asyncio, "to_thread", new=AsyncMock()) as to_thread,
        ):
            result = await main.delete_pending_draft("t", db=db)
        self.assertIn("deleted successfully", result["message"])
        evict.assert_awaited_once_with("t")
        to_thread.assert_awaited_once_with(main._delete_draft_row_sync, db, "t")


class PublishedAnalyticsTests(unittest.TestCase):
    def test_aggregate_published_rows_returns_chronological_daily_and_category_counts(self):
        rows = [
            ("2026-06-03", main.ContentCategory.AI_JOBS, 2),
            ("2026-06-02", main.ContentCategory.AI_NEWS, 1),
            ("2026-06-03", main.ContentCategory.AI_NEWS, 3),
        ]
        result = main._aggregate_published_analytics(rows)
        self.assertEqual([item["date"] for item in result["dates"]], ["2026-06-02", "2026-06-03"])
        self.assertEqual(result["total"], 6)
        self.assertEqual(result["totals"]["ai_news"], 4)
        self.assertEqual(result["totals"]["ai_jobs"], 2)
        self.assertEqual(result["dates"][1]["total"], 5)


class GeneratedMemeApiTests(unittest.IsolatedAsyncioTestCase):
    async def test_missing_revision_meme_is_recreated_from_pending_draft(self):
        filename = "rev_a68ef926d5.png"
        draft = {
            "meme_web_url": f"/static/memes/generated/{filename}",
            "meme_template_id": "two_buttons",
            "meme_top_text": "Original caption",
            "meme_bottom_text": "Updated caption",
        }

        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / filename

            def create_image(*args, **kwargs):
                Path(kwargs["output_path"]).write_bytes(b"test png")

            with (
                patch.object(main, "GENERATED_MEMES_DIR", directory),
                patch.object(main.redis_cache, "get_all_pending_threads", new=AsyncMock(return_value=[draft])),
                patch.object(main.asyncio, "to_thread", new=AsyncMock(side_effect=create_image)) as render,
            ):
                response = await main.get_generated_meme(filename)

            self.assertTrue(target.is_file())
            self.assertEqual(response.path, str(target))
            render.assert_awaited_once()
            self.assertEqual(render.await_args.kwargs["template_id"], "two_buttons")
            self.assertEqual(render.await_args.kwargs["new_top_text"], "Original caption")

    async def test_missing_generated_meme_is_recreated_from_pending_draft(self):
        filename = "meme_ai_scam_26335773_0b49c3.png"
        draft = {
            "meme_web_url": f"/static/memes/generated/{filename}",
            "meme_template_id": "expanding_brain",
            "meme_top_text": "Before",
            "meme_bottom_text": "After",
        }

        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / filename

            def create_image(*args, **kwargs):
                Path(kwargs["output_path"]).write_bytes(b"test png")

            with (
                patch.object(main, "GENERATED_MEMES_DIR", directory),
                patch.object(main.redis_cache, "get_all_pending_threads", new=AsyncMock(return_value=[draft])),
                patch.object(main.asyncio, "to_thread", new=AsyncMock(side_effect=create_image)) as render,
            ):
                response = await main.get_generated_meme(filename)

            self.assertTrue(target.is_file())
            self.assertEqual(response.path, str(target))
            render.assert_awaited_once()
            self.assertEqual(render.await_args.kwargs["template_id"], "expanding_brain")

    async def test_missing_revision_meme_without_draft_returns_404(self):
        with (
            patch.object(main, "GENERATED_MEMES_DIR", "missing-test-assets"),
            patch.object(main.redis_cache, "get_all_pending_threads", new=AsyncMock(return_value=[])) as drafts,
        ):
            with self.assertRaises(HTTPException) as raised:
                await main.get_generated_meme("rev_missing123.png")
        self.assertEqual(raised.exception.status_code, status.HTTP_404_NOT_FOUND)
        drafts.assert_awaited_once()


class MediaApiTests(unittest.IsolatedAsyncioTestCase):
    async def test_media_upload_without_pending_draft_returns_404(self):
        upload = SimpleNamespace(filename="photo.png", content_type="image/png")
        with patch.object(main.redis_cache, "get_fast_cache", new=AsyncMock(return_value=None)):
            with self.assertRaises(HTTPException) as raised:
                await main.upload_draft_media("missing", upload)
        self.assertEqual(raised.exception.status_code, status.HTTP_404_NOT_FOUND)

    async def test_media_upload_rejects_unsupported_file_type(self):
        upload = SimpleNamespace(filename="script.exe", content_type="application/octet-stream")
        with patch.object(main.redis_cache, "get_fast_cache", new=AsyncMock(return_value={"thread_id": "t"})):
            with self.assertRaises(HTTPException) as raised:
                await main.upload_draft_media("t", upload)
        self.assertEqual(raised.exception.status_code, status.HTTP_415_UNSUPPORTED_MEDIA_TYPE)

    async def test_clear_media_missing_pending_draft_returns_404(self):
        with patch.object(main.redis_cache, "get_fast_cache", new=AsyncMock(return_value=None)):
            with self.assertRaises(HTTPException) as raised:
                await main.clear_draft_media("missing")
        self.assertEqual(raised.exception.status_code, status.HTTP_404_NOT_FOUND)


if __name__ == "__main__":
    unittest.main()
