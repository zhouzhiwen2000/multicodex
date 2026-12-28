import base64
import io
import json
import os
import shutil
import sqlite3
import subprocess
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock, patch

import history
import runtime
import server
import wire


class History(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        patcher = patch.object(history, "HOME", self.base)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.file = self.base / "sessions" / "sample.jsonl"
        self.file.parent.mkdir()
        m = patch.dict(
            history.INDEX,
            {
                "test": {
                    "id": "test",
                    "cwd": str(self.base),
                    "rollout_path": str(self.file),
                }
            },
        )
        m.start()
        self.addCleanup(m.stop)

    def image_records(self):
        # Deliberately use different rollout ordinals than the SQLite projection.
        keys = []
        views = []
        blocks = []
        png = b"\x89PNG\r\n\x1a\n"
        with closing(sqlite3.connect(self.base / "thread_history_1.sqlite")) as db:
            db.execute("CREATE TABLE thread_items(thread_id,rollout_ordinal,item_json)")
            for i in (1, 2):
                item = {
                    "type": "imageView",
                    "id": f"img{i}",
                    "path": f"deleted-{i}.png",
                }
                db.execute(
                    "INSERT INTO thread_items VALUES ('test', ?, ?)",
                    (i + 10, history.encode(item)),
                )
                keys.append(history.indexed_row("test", i + 10, 0, item)["images"][0])
                views.append(
                    {
                        "type": "event_msg",
                        "payload": {
                            "type": "item_completed",
                            "item": dict(item, type="ImageView"),
                        },
                    }
                )
                content = base64.b64encode(png + bytes([i])).decode()
                blocks.append(
                    {
                        "type": "input_image",
                        "image_url": "data:image/png;base64," + content,
                    }
                )
            db.commit()
        events = [
            *views,
            {"type": "token_usage_record", "payload": {}},
            {
                "type": "response_item",
                "payload": {"type": "custom_tool_call_output", "output": blocks},
            },
        ]
        self.file.write_text(
            "".join(history.encode(e) + "\n" for e in events), encoding="utf8"
        )
        self.addCleanup(history.image_index.cache_clear)
        return keys, events

    def test_viewed_images_from_same_tool_in_order(self):
        keys, _ = self.image_records()
        for i in (2, 1):
            result = history.detail("test", keys[i - 1])
            self.assertTrue(result["saved"])
            self.assertEqual(base64.b64decode(result["data"])[-1], i)
        with self.assertRaises(ValueError):
            history.detail("other", keys[0])
        original = self.base / "deleted-1.png"
        original.write_bytes(b"\x89PNG\r\n\x1a\noriginal")
        result = history.detail("test", keys[0])
        self.assertFalse(result["saved"])
        self.assertEqual(base64.b64decode(result["data"]), original.read_bytes())

    def test_no_guessing_when_a_tool_result_is_ambiguous(self):
        keys, events = self.image_records()
        boundary = {"type": "event_msg", "payload": {"type": "task_complete"}}
        for rows in (events[1:], [*events[:-1], boundary, events[-1]]):
            self.file.write_text(
                "".join(history.encode(e) + "\n" for e in rows), encoding="utf8"
            )
            with self.assertRaises(ValueError):
                history.detail("test", keys[1])

    def test_external_file_is_not_used_as_a_fallback(self):
        keys, _ = self.image_records()
        with tempfile.TemporaryDirectory() as other:
            path = Path(other) / "private.png"
            path.write_bytes(b"\x89PNG\r\n\x1a\nprivate")
            item = {"type": "imageView", "id": "img1", "path": str(path)}
            with closing(sqlite3.connect(self.base / "thread_history_1.sqlite")) as db:
                db.execute(
                    "UPDATE thread_items SET item_json=? WHERE rollout_ordinal=11",
                    (history.encode(item),),
                )
                db.commit()
            result = history.detail("test", keys[0])
            self.assertTrue(result["saved"])
            self.assertEqual(base64.b64decode(result["data"])[-1], 1)

    @unittest.skipUnless(shutil.which("zstd"), "requires zstd")
    def test_zstd_image_recovery(self):
        keys, _ = self.image_records()
        subprocess.run(["zstd", "-q", str(self.file)], check=True)
        self.file.unlink()
        for i, key in enumerate(keys, 1):
            result = history.detail("test", key)
            self.assertEqual(base64.b64decode(result["data"])[-1], i)
        with patch.object(shutil, "which", return_value=None):
            history.image_index.cache_clear()
            with self.assertRaisesRegex(ValueError, "zstd"):
                history.detail("test", keys[0])

    def test_large_output_lazy_and_read_only(self):
        picture = base64.b64encode(b"\x89PNG\r\n\x1a\n" + bytes(512)).decode()
        events = [
            {"type": "event_msg", "payload": {"type": "task_started", "turn_id": "t"}},
            {
                "type": "event_msg",
                "payload": {
                    "type": "item_completed",
                    "item": {
                        "type": "UserMessage",
                        "content": [{"type": "text", "text": "问题"}],
                    },
                },
            },
            {
                "type": "response_item",
                "payload": {
                    "type": "custom_tool_call_output",
                    "output": [
                        {
                            "type": "input_image",
                            "image_url": "data:image/png;base64," + picture,
                        }
                    ],
                },
            },
            {
                "type": "event_msg",
                "payload": {
                    "type": "item_completed",
                    "item": {
                        "type": "CommandExecution",
                        "command": ["sample"],
                        "aggregated_output": "x" * (25 * 1024 * 1024),
                    },
                },
            },
            {
                "type": "event_msg",
                "payload": {
                    "type": "item_completed",
                    "item": {
                        "type": "AgentMessage",
                        "content": [{"type": "text", "text": "回复"}],
                    },
                },
            },
        ]
        self.file.write_text(
            "".join(history.encode(e) + "\n" for e in events), encoding="utf8"
        )
        prior = self.file.stat().st_mtime_ns
        page = history.history("test")
        rows = page["rows"]
        while page["before"]:
            page = history.history("test", before=page["before"])
            rows = page["rows"] + rows
        self.assertLess(len(history.encode(rows)), 3000)
        self.assertEqual(rows[-1]["text"], "回复")
        key = next(r["images"][0] for r in rows if r["images"])
        self.assertEqual(history.detail("test", key)["data"], picture)
        with self.assertRaises(ValueError):
            history.detail("wrong", key)
        self.assertEqual(self.file.stat().st_mtime_ns, prior)
        self.assertNotIn(picture, history.encode(rows))

    def test_index_paging_without_rollout(self):
        with sqlite3.connect(self.base / "thread_history_1.sqlite") as db:
            db.executescript("""
              CREATE TABLE thread_turns(thread_id,rollout_ordinal,status,turn_id,started_at,duration_ms,completed_at);
              CREATE TABLE thread_items(thread_id,rollout_ordinal,created_at_ms,item_json,item_type);
              CREATE TABLE thread_history_projection_state(thread_id,next_rollout_ordinal,items_revision);
              INSERT INTO thread_history_projection_state VALUES ('test', 100, 1);
            """)
            for i in range(14):
                db.execute(
                    "insert into thread_turns values('test',?,'completed',?,1,10,2)",
                    (i * 10, str(i)),
                )
                db.execute(
                    "insert into thread_items values('test',?,1,?,'agentMessage')",
                    (
                        i * 10 + 1,
                        history.encode({"type": "agentMessage", "text": str(i)}),
                    ),
                )
        db.close()
        result = history.history("test")
        self.assertTrue(history.history("test", revision=result["revision"])["same"])
        seen = []
        while True:
            seen = [
                r["text"] for r in result["rows"] if r["role"] == "assistant"
            ] + seen
            if not result["before"]:
                break
            result = history.history("test", before=result["before"])
        self.assertEqual(seen, list(map(str, range(14))))
        self.assertIsNone(
            history.picture_path("test", dict(type="imageView", path="../private.jpg"))
        )

    def test_legacy_partial_line(self):
        self.file.write_bytes(
            b'{"type":"event_msg","payload":{"type":"user_message","message":"first"}}\n{"type":'
        )
        initial = history.history("test")
        self.assertEqual(len(initial["rows"]), 1)
        with self.file.open("ab") as f:
            f.write(
                b'"event_msg","payload":{"type":"agent_message","message":"second"}}\n'
            )
        self.assertEqual(
            history.history("test", revision=initial["revision"])["rows"][-1]["text"],
            "second",
        )


class Controls(unittest.TestCase):
    def test_permission_changes_are_explicit_and_blocked_during_work(self):
        c = runtime.Runtime()
        c.attached["t"] = "fixture"
        c.call = Mock()
        with self.assertRaises(ValueError):
            c.action("permissions", "t", {"permission": "arbitrary"})
        c.active["t"] = "turn"
        with self.assertRaises(ValueError):
            c.action("permissions", "t", {"permission": "danger-full-access"})
        c.call.assert_not_called()
        c.active.clear()
        c.action("permissions", "t", {"permission": "danger-full-access"})
        c.call.assert_called_once_with(
            "thread/settings/update",
            {
                "threadId": "t",
                "approvalPolicy": "never",
                "sandboxPolicy": {"type": "dangerFullAccess"},
            },
        )
        self.assertIsNone(c.snapshot("t")["permission"])

    def test_new_thread_does_not_send_under_unexpected_permissions(self):
        c = runtime.Runtime()
        c.ensure = Mock()
        c.call = Mock(
            return_value={
                "thread": {"id": "t"},
                "sandbox": {"type": "dangerFullAccess"},
                "approvalPolicy": "never",
            }
        )
        with self.assertRaises(ValueError):
            c.action(
                "sendWithPermissions", "", {"text": "test", "permission": "read-only"}
            )
        self.assertEqual(c.call.call_count, 1)
        self.assertEqual(c.call.call_args.args[1]["sandbox"], "read-only")
        c.start({})
        self.assertNotIn("sandbox", c.call.call_args.args[1])
        self.assertNotIn("approvalPolicy", c.call.call_args.args[1])

    def test_prompts_scoped_by_thread_and_turn(self):
        c = runtime.Runtime()
        c.write = Mock()
        c.event(
            dict(method="turn/started", params=dict(threadId="t", turn={"id": "a"}))
        )
        c.event(
            dict(
                id=21,
                method="item/tool/requestUserInput",
                params=dict(threadId="t", questions=[{"id": "q", "question": "test"}]),
            )
        )
        self.assertEqual(c.snapshot("other")["prompts"], [])
        key = c.snapshot("t")["prompts"][0]["key"]
        reply = dict(key=key, choice="accept", answers={"q": "ok"})
        with self.assertRaises(ValueError):
            c.answer("other", reply)
        c.answer("t", reply)
        c.write.assert_called_once_with(
            {"id": 21, "result": {"answers": {"q": {"answers": ["ok"]}}}}
        )
        with self.assertRaises(ValueError):
            c.answer("t", reply)
        c.event(
            dict(
                method="item/completed",
                params=dict(
                    threadId="t",
                    turnId="a",
                    item={
                        "id": "x",
                        "type": "agentMessage",
                        "questions": [{"title": "new"}],
                    },
                ),
            )
        )
        self.assertEqual(len(c.snapshot("t")["prompts"]), 1)
        c.event(
            dict(method="turn/completed", params=dict(threadId="t", turn={"id": "a"}))
        )
        self.assertEqual(c.snapshot("t")["prompts"], [])

    def test_async_reply_pairs_each_question_once(self):
        c = runtime.Runtime()
        c.call = Mock()
        c.active["t"] = "turn"
        c.event(
            dict(
                method="item/completed",
                params=dict(
                    threadId="t",
                    turnId="turn",
                    item={
                        "id": "call",
                        "type": "agentMessage",
                        "questions": [{"title": "Which OS?"}, {"title": "Continue?"}],
                    },
                ),
            )
        )
        prompt = c.snapshot("t")["prompts"][0]
        self.assertEqual(prompt["call"], "call")
        c.answer(
            "t",
            dict(key=prompt["key"], choice="accept", answers={"1": "Yes", "0": "Linux"}),
        )
        method, data = c.call.call_args.args
        self.assertEqual(method, "turn/steer")
        self.assertEqual(data["expectedTurnId"], "turn")
        replies = json.loads(data["input"][0]["text"].splitlines()[1])
        self.assertEqual(
            [(q["question"], q["answer"]) for q in replies],
            [("Which OS?", "Linux"), ("Continue?", "Yes")],
        )

    def test_tool_approval_is_never_implicit(self):
        c = runtime.Runtime()
        c.write = Mock()
        for method in (
            "item/commandExecution/requestApproval",
            "item/fileChange/requestApproval",
            "item/permissions/requestApproval",
        ):
            c.event(
                dict(
                    id=3,
                    method=method,
                    params=dict(threadId="t", permissions={"network": {}}),
                )
            )
            key = c.snapshot("t")["prompts"][0]["key"]
            c.write.assert_not_called()
            c.answer("t", dict(key=key, choice="decline"))
            c.write.assert_called_once()
            self.assertNotIn("accept", str(c.write.call_args))
            c.write.reset_mock()

    def test_ssh_target_and_port(self):
        for host in ["-oProxyCommand=bad", "root@-h", "a;b", "localhost -p 1", "a\nb"]:
            with self.assertRaises(ValueError):
                server.validate_remote(dict(target=host))
        c = server.command(server.validate_remote(dict(target="test@host", port=2222)))
        self.assertIn("StrictHostKeyChecking=yes", c)
        self.assertIn("BatchMode=yes", c)
        self.assertEqual(c[-2], "test@host")
        self.assertNotIn("test@host", c[-1])

    @patch.object(server, "distros", return_value=[])
    def test_window_reopens_without_stopping_the_service(self, _distros):
        with patch.object(server, "CONFIG") as config:
            config.is_file.return_value = False
            backend = server.Backend(0)
        with backend:
            with self.assertRaises(OSError):
                with server.Backend(backend.server_port):
                    pass

            def event(action, owner="a"):
                return backend.window.request(dict(action=action, owner=owner))

            backend.hosts.writes = 1
            self.assertTrue(event("open"))
            self.assertFalse(event("open", "b"))
            self.assertEqual(event("wait"), "focus")
            self.assertTrue(event("close"))
            self.assertEqual(event("wait"), "close")
            event("release")
            self.assertFalse(backend.hosts.closing)
            self.assertTrue(event("open", "b"))
            backend.window.expires = 0
            self.assertTrue(event("open", "c"))
            self.assertEqual(event("wait", "b"), "close")
            self.assertEqual(backend.hosts.writes, 1)

    @patch.object(server, "distros", return_value=[])
    def test_exit_respects_active_tasks_and_writes(self, _distros):
        with patch.object(server, "CONFIG") as config:
            config.is_file.return_value = False
            hosts = server.Hosts()
        ch = Mock()
        ch.proc.poll.return_value = None
        ch.request.return_value = True
        hosts.channels["local"] = ch
        with self.assertRaises(ValueError):
            hosts.prepare_close()
        self.assertFalse(hosts.closing)
        ch.request.return_value = False
        hosts.writes = 1
        with self.assertRaises(ValueError):
            hosts.prepare_close()
        hosts.writes = 0
        hosts.prepare_close()
        self.assertTrue(hosts.closing)
        with self.assertRaises(ValueError):
            hosts.handle({"op": "send", "host": "local"})

    def test_websocket_frames(self):
        for size in (0, 125, 126, 65535, 65536):
            data = os.urandom(size)
            raw = wire.frame(data)
            start = 2 if size < 126 else 4 if size <= 65535 else 10
            mask = raw[start : start + 4]
            self.assertEqual(
                bytes(x ^ mask[i % 4] for i, x in enumerate(raw[start + 4 :])), data
            )
        pong = Mock()
        self.assertEqual(
            list(wire.messages(io.BytesIO(b"\x01\x01a\x89\x01c\x80\x01b"), pong)),
            [b"ab"],
        )
        pong.assert_called_once_with(b"c")
