import asyncio
import sys
import unittest
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock, patch

# The local dev environment may omit the production ONNX dependency. These tests
# mock workflows and never execute embedding inference, so stub only its import.
fastembed_stub = ModuleType("fastembed")
fastembed_stub.TextEmbedding = object
sys.modules.setdefault("fastembed", fastembed_stub)

from agents import graph as graph_module
from agents.state import PostState
from cache.redis_client import RedisCacheManager
from main import AutoPilotRequest, TriggerRequest, get_auto_pilot_setting, trigger_new_draft, update_auto_pilot_setting
from services import scheduler


class AutoPilotRedisSettingTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.cache = object.__new__(RedisCacheManager)
        self.cache.client = AsyncMock()

    async def test_missing_setting_defaults_to_manual_mode(self):
        self.cache.client.get.return_value = None

        self.assertFalse(await self.cache.get_auto_pilot_enabled())
        self.cache.client.get.assert_awaited_once_with(RedisCacheManager.AUTO_PILOT_SETTING_KEY)

    async def test_setting_reads_enabled_and_disabled_values(self):
        for stored, expected in ((b"1", True), (b"true", True), (b"0", False), (None, False)):
            with self.subTest(stored=stored):
                self.cache.client.get.return_value = stored
                self.assertIs(await self.cache.get_auto_pilot_enabled(), expected)

    async def test_setting_can_be_enabled_and_disabled(self):
        await self.cache.set_auto_pilot_enabled(True)
        await self.cache.set_auto_pilot_enabled(False)

        self.assertEqual(
            self.cache.client.set.await_args_list,
            [
                unittest.mock.call(RedisCacheManager.AUTO_PILOT_SETTING_KEY, "1"),
                unittest.mock.call(RedisCacheManager.AUTO_PILOT_SETTING_KEY, "0"),
            ],
        )


class HumanReviewModeTests(unittest.TestCase):
    def setUp(self):
        self.state: PostState = {
            "thread_id": "test-thread",
            "category": "ai_news",
            "draft_text": "Generated draft",
            "auto_approve": False,
        }
        self.cache = SimpleNamespace(cache_pending_thread=AsyncMock())

    def run_review(self, state, interrupt_result):
        with (
            patch.object(graph_module, "redis_cache", self.cache),
            patch.object(graph_module.asyncio, "to_thread", new=AsyncMock(return_value=None)),
            patch.object(graph_module, "_upsert_pending_post_sync"),
            patch.object(graph_module, "interrupt", return_value=interrupt_result) as interrupt_mock,
        ):
            result = asyncio.run(graph_module.human_review_node(state))
        return result, interrupt_mock

    def test_manual_mode_still_interrupts_for_review(self):
        result, interrupt_mock = self.run_review(
            self.state,
            {"action": "revise", "feedback": "Change the opening"},
        )

        interrupt_mock.assert_called_once()
        self.assertEqual(result.goto, "reviser_node")
        self.assertEqual(result.update["human_feedback"], "Change the opening")

    def test_manual_approval_still_routes_to_publish_node(self):
        result, interrupt_mock = self.run_review(
            self.state,
            {"action": "approve", "include_image": False, "publish_linkedin": True, "publish_reddit": False},
        )

        interrupt_mock.assert_called_once()
        self.assertEqual(result.goto, "publish_node")
        self.assertFalse(result.update["include_image"])

    def test_auto_pilot_skips_review_and_publishes_linkedin_only(self):
        state = {**self.state, "auto_approve": True}
        result, interrupt_mock = self.run_review(state, None)

        interrupt_mock.assert_not_called()
        self.assertEqual(result.goto, "publish_node")
        self.assertTrue(result.update["publish_linkedin"])
        self.assertFalse(result.update["publish_reddit"])


class AutoPilotApiTests(unittest.IsolatedAsyncioTestCase):
    async def test_get_and_update_setting_use_persistent_cache(self):
        with patch("main.redis_cache.get_auto_pilot_enabled", new=AsyncMock(return_value=False)) as get_setting:
            self.assertEqual(await get_auto_pilot_setting(), {"enabled": False})
            get_setting.assert_awaited_once()

        with patch("main.redis_cache.set_auto_pilot_enabled", new=AsyncMock()) as set_setting:
            self.assertEqual(await update_auto_pilot_setting(AutoPilotRequest(enabled=True)), {"enabled": True})
            set_setting.assert_awaited_once_with(True)

    async def test_trigger_passes_saved_mode_and_returns_workflow_status(self):
        for enabled, workflow_status in ((False, "pending_review"), (True, "published")):
            with self.subTest(enabled=enabled):
                graph = SimpleNamespace(ainvoke=AsyncMock(return_value={"status": workflow_status}))
                with (
                    patch("main.get_compiled_graph", new=AsyncMock(return_value=graph)),
                    patch("main.redis_cache.get_auto_pilot_enabled", new=AsyncMock(return_value=enabled)),
                    patch("main.redis_cache.get_fast_cache", new=AsyncMock(return_value=None)),
                ):
                    response = await trigger_new_draft(TriggerRequest(category="ai_news"))

                initial_state = graph.ainvoke.await_args.args[0]
                self.assertIs(initial_state["auto_approve"], enabled)
                self.assertTrue(initial_state["publish_linkedin"])
                self.assertFalse(initial_state["publish_reddit"])
                self.assertEqual(response["status"], workflow_status)
                self.assertIn("auto-published" if enabled else "paused", response["message"])


class SchedulerAutoPilotTests(unittest.TestCase):
    def test_scheduled_workflow_reads_setting_and_propagates_mode(self):
        graph = SimpleNamespace(ainvoke=AsyncMock(return_value={"status": "published"}))

        with (
            patch.object(scheduler, "get_compiled_graph", new=AsyncMock(return_value=graph)),
            patch.object(scheduler.redis_cache, "get_auto_pilot_enabled", new=AsyncMock(return_value=True)),
            patch.object(scheduler, "_run_async", side_effect=lambda coroutine: asyncio.run(coroutine)),
        ):
            response = scheduler.run_category_workflow.run("ai_news")

        initial_state = graph.ainvoke.await_args.args[0]
        self.assertTrue(initial_state["auto_approve"])
        self.assertEqual(response["status"], "published")

    def test_daily_batch_enqueues_each_category_with_spacing(self):
        fake_results = [SimpleNamespace(id=f"task-{index}") for index in range(4)]
        with patch.object(scheduler.run_category_workflow, "apply_async", side_effect=fake_results) as enqueue:
            response = scheduler.schedule_morning_batch.run()

        self.assertEqual(response["queued_count"], 4)
        self.assertEqual(
            [task["category"] for task in response["tasks"]],
            list(scheduler.MORNING_BATCH_CATEGORIES),
        )
        self.assertEqual(
            [call.kwargs["countdown"] for call in enqueue.call_args_list],
            [0, 900, 1800, 2700],
        )


if __name__ == "__main__":
    unittest.main()
