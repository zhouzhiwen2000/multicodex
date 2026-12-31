import threading
import unittest
from unittest.mock import Mock, patch

from runtime import Runtime, ensure_daemon


class SessionConnections(unittest.TestCase):
    def setUp(self):
        self.c = Runtime()
        self.c.attached.update(a="test", b="other")
        self.c.call = Mock(return_value={"status": "unsubscribed"})
        self.c.ensure = Mock(side_effect=AssertionError("Do not launch a worker"))

    def detach(self, **options):
        return self.c.action("detach", "a", options)

    def test_detach_releases_only_selected_session(self):
        c = self.c
        c.permissions.update(a="read-only", b="workspace-write")
        c.live["a"] = {"delta": "old"}
        c.goals["a"] = {"status": "paused"}
        c.active["b"] = "job"
        c.requests["other"] = (7, "b", "method", {})
        self.assertEqual(self.detach()["status"], "unsubscribed")
        c.call.assert_called_once_with("thread/unsubscribe", {"threadId": "a"})
        self.assertEqual(self.detach()["status"], "notSubscribed")
        self.assertEqual(c.call.call_count, 1)
        c.event(
            dict(
                method="thread/goal/updated",
                params={"threadId": "a", "goal": {"status": "active"}},
            )
        )
        live = c.snapshot("a")
        self.assertTrue(live["detached"])
        self.assertFalse(live["connected"])
        self.assertNotIn("delta", live)
        self.assertIsNone(live["permission"])
        self.assertIsNone(live["goal"])
        self.assertEqual(c.snapshot("b")["turn"], "job")
        self.assertEqual(len(c.snapshot("b")["prompts"]), 1)

    def test_already_unsubscribed_or_unloaded(self):
        for status in ("notSubscribed", "notLoaded"):
            self.setUp()
            self.c.call.return_value = {"status": status}
            self.detach()
            self.assertNotIn("a", self.c.attached)

    def test_failed_detach_never_claims_success(self):
        self.c.call.return_value = {}
        with self.assertRaises(ValueError):
            self.detach()
        self.c.call.side_effect = ValueError("unsupported")
        with self.assertRaisesRegex(ValueError, "unsupported"):
            self.detach()
        self.assertTrue(self.c.snapshot("a")["connected"])
        self.assertFalse(self.c.snapshot("a")["detached"])

    def test_running_shared_turn_needs_matching_confirmation(self):
        c = self.c
        c.shared = True
        c.active["a"] = "turn"
        self.assertEqual(self.detach(), {"status": "confirmActive", "turn": "turn"})
        self.assertEqual(self.detach(turn="stale")["status"], "confirmActive")
        c.call.assert_not_called()
        self.detach(turn="turn")
        c.call.assert_called_once_with("thread/unsubscribe", {"threadId": "a"})
        self.assertNotIn("a", c.active)

    def test_pending_input_and_goals_are_not_lost(self):
        c = self.c
        c.shared = True
        c.active["a"] = "turn"
        c.requests["q"] = (5, "a", "method", {})
        self.assertEqual(self.detach(turn="turn")["status"], "confirmIdle")
        self.assertIn("q", c.requests)
        c.requests.clear()
        c.async_questions["a"] = {"key": "q2"}
        self.assertEqual(self.detach(turn="turn")["status"], "confirmIdle")
        self.assertIn("a", c.async_questions)
        c.goals["a"] = {"status": "active"}
        self.assertEqual(self.detach(whenIdle=True)["status"], "queued")
        c.event(
            dict(
                method="turn/completed", params=dict(threadId="a", turn=dict(id="turn"))
            )
        )
        c.call.assert_not_called()
        self.assertTrue(c.snapshot("a")["detachPending"])
        triggered = threading.Event()

        def notify(*args):
            triggered.set()
            return {"status": "unsubscribed"}

        c.call.side_effect = notify
        c.event(dict(method="thread/goal/cleared", params=dict(threadId="a")))
        self.assertTrue(triggered.wait(3))
        with c.actions:
            self.assertTrue(c.snapshot("a")["detached"])

    def test_can_cancel_deferred_detach_without_stopping_turn(self):
        c = self.c
        c.active["a"] = "turn"
        self.assertEqual(self.detach(turn="turn")["status"], "confirmIdle")
        self.assertEqual(self.detach(whenIdle=True)["status"], "queued")
        self.assertEqual(self.detach(cancel=True)["status"], "cancelled")
        self.assertEqual(c.active["a"], "turn")
        c.event(
            dict(
                method="turn/completed", params=dict(threadId="a", turn=dict(id="turn"))
            )
        )
        self.assertTrue(c.snapshot("a")["connected"])
        self.assertFalse(c.snapshot("a")["detachPending"])
        c.call.assert_not_called()

    def test_shared_goal_can_detach_between_turns(self):
        self.c.shared = True
        self.c.goals["a"] = {"status": "active"}
        result = self.detach()
        self.assertEqual(result["status"], "confirmActive")
        self.assertEqual(self.detach(turn=result["turn"])["status"], "unsubscribed")

    def test_foreign_running_session_cannot_be_resumed_from_disk(self):
        c = self.c
        c.ensure = Mock()
        c.shared = True
        c.call.side_effect = [{"data": ["a"], "nextCursor": "next"}, {"data": ["b"]}]
        with (
            patch("runtime.record", return_value={}),
            patch("runtime.history", return_value={"running": True}),
            self.assertRaises(ValueError),
        ):
            c.attach("other")
        self.assertEqual(
            [a.args[0] for a in c.call.call_args_list], ["thread/loaded/list"] * 2
        )

    @patch("runtime.subprocess.run")
    def test_daemon_start_once_and_reuse(self, run):
        running = Mock(returncode=0, stdout=b'{"status":"running"}')
        run.side_effect = [Mock(returncode=1), Mock(returncode=0), running, running]
        self.assertTrue(ensure_daemon(["codex"], {}))
        self.assertTrue(ensure_daemon(["codex"], {}))
        self.assertEqual(
            [a.args[0][-1] for a in run.call_args_list],
            ["version", "start", "version", "version"],
        )

    def test_native_close_clears_stale_attachment(self):
        self.c.event(dict(method="thread/closed", params=dict(threadId="a")))
        self.assertFalse(self.c.snapshot("a")["connected"])
        self.assertTrue(self.c.snapshot("b")["connected"])
