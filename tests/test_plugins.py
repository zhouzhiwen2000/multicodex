import os
import tempfile
import unittest
import uuid
from unittest.mock import Mock, patch
from pathlib import Path

import runtime


class Plugins(unittest.TestCase):
    def test_edge_chooser_keeps_existing_tabs_and_uses_separate_output(self):
        config = runtime.with_browser({}, Path("demo-profile"), ("node", "cli.js"))[
            "config"
        ]
        extension = config["mcp_servers.multicodex_edge"]
        flags = extension["args"]
        self.assertIn("--extension", flags)
        self.assertEqual(flags[flags.index("--browser") + 1], "msedge")
        self.assertNotIn("--close-tabs-on-disconnect", flags)
        self.assertNotIn("--user-data-dir", flags)
        self.assertNotIn("--reuse-tab-group", flags)
        self.assertNotIn("env", extension)
        self.assertEqual(extension["default_tools_approval_mode"], "prompt")
        self.assertNotIn(str(Path("demo-profile") / "output"), flags)
        self.assertIn("browser_run_code_unsafe", extension["disabled_tools"])

    @patch.object(runtime, "edge_server", return_value=("node", "cli.js"))
    def test_browser_preflight_matches_explicit_choice(self, _server):
        c = runtime.Runtime()
        c.attached["t"] = "model"
        for mode, name in [
            ("extension", "multicodex_edge"),
            ("isolated", "multicodex_browser"),
            (True, "multicodex_browser"),
        ]:
            c.call = Mock(
                side_effect=[
                    dict(data=[dict(name=name, tools=dict(browser_navigate={}))]),
                    dict(turn=dict(status="inProgress")),
                ]
            )
            c.action("send", "t", dict(text="check", browser=mode))
            self.assertEqual(c.call.call_args_list[0].args[1]["serverName"], name)
            self.assertEqual(c.call.call_args.args[0], "turn/start")
        c.call = Mock(
            return_value=dict(
                data=[dict(name="multicodex_browser", tools=dict(browser_navigate={}))]
            )
        )
        with self.assertRaisesRegex(ValueError, "Edge"):
            c.action("send", "t", dict(text="test", browser="extension"))
        self.assertEqual(c.call.call_count, 1)

    def test_native_mention(self):
        ref = "[@Chrome](plugin://chrome@openai-bundled)"
        self.assertEqual(
            list(runtime.plugin_input(ref + " " + ref)),
            [
                dict(
                    type="mention", name="Chrome", path="plugin://chrome@openai-bundled"
                )
            ],
        )
        self.assertEqual(list(runtime.plugin_input("[@file](plugin://../local)")), [])
        c = runtime.Runtime()
        c.attached["s"] = "model"
        c.active["s"] = "t"
        c.call = Mock(return_value={})
        c.action("steer", "s", dict(turn="t", text=ref + " test"))
        items = c.call.call_args.args[1]["input"]
        self.assertEqual(items[0]["text"], ref + " test")
        self.assertEqual(items[1]["path"], "plugin://chrome@openai-bundled")

    def test_installed_plugins_only(self):
        c = runtime.Runtime()
        c.ensure = Mock()
        plugin = dict(id="helper@tools", name="helper", enabled=True, installed=True)
        values = dict(
            marketplaces=[
                dict(
                    name="tools",
                    plugins=[
                        plugin,
                        plugin,
                        dict(plugin, id="hidden@tools", installed=False),
                        dict(
                            plugin, id="blocked@tools", availability="DISABLED_BY_ADMIN"
                        ),
                    ],
                )
            ]
        )
        c.call = Mock(side_effect=[ValueError("Method not found"), values])
        result = c.action("plugins", None, dict(cwd=str(Path.cwd())))
        self.assertEqual([v["id"] for v in result], ["helper@tools", "blocked@tools"])
        self.assertFalse(result[1]["enabled"])
        self.assertEqual(
            c.call.call_args.args, ("plugin/list", dict(cwds=[str(Path.cwd())]))
        )

    def test_confirmation_scope_and_safe_display(self):
        c = runtime.Runtime()
        c.write = Mock()
        params = dict(
            threadId="s",
            mode="form",
            message="Open page?",
            requestedSchema=dict(type="object", properties={}),
            _meta=dict(
                tool_name="browser_navigate",
                tool_params_display=[dict(name="url", value="https://example.com")],
                tool_params={"key": "private-value"},
            ),
        )
        c.event(dict(id=7, method=runtime.ELICIT, params=params))
        c.write.assert_not_called()
        self.assertEqual(c.snapshot("other")["prompts"], [])
        p = c.snapshot("s")["prompts"][0]
        self.assertFalse(p["declineOnly"])
        self.assertIn("https://example.com", str(p["info"]))
        self.assertNotIn("private-value", str(p))
        choice = dict(key=p["key"], choice="accept")
        with self.assertRaises(ValueError):
            c.answer("other", choice)
        c.answer("s", choice)
        c.write.assert_called_once_with(
            dict(id=7, result={"action": "accept", "content": {}, "_meta": None})
        )
        with self.assertRaises(ValueError):
            c.answer("s", choice)

    def test_auth_and_nonempty_forms_cannot_be_accepted(self):
        for params in [
            dict(mode="url", message="Login"),
            dict(
                mode="form",
                message="Name",
                requestedSchema=dict(type="object", properties={"name": {}}),
            ),
        ]:
            with self.assertRaises(ValueError):
                runtime.rpc_answer(runtime.ELICIT, params, "accept", {})
            self.assertEqual(
                runtime.rpc_answer(runtime.ELICIT, params, "decline", {})["action"],
                "decline",
            )

    @patch.object(runtime, "edge_server", return_value=("node", "cli.js"))
    def test_resume_reuses_profile_fork_isolates(self, _server):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.dict(os.environ, LOCALAPPDATA=tmp),
        ):
            c = runtime.Runtime()
            sid = str(uuid.uuid4())
            c.call = Mock(return_value={"thread": {"id": sid}})

            def profile():
                args = c.call.call_args.args[1]
                server = args["config"]["mcp_servers.multicodex_browser"]
                flags = server["args"]
                self.assertIn("--sandbox", flags)
                self.assertNotIn("--extension", flags)
                self.assertIn("browser_run_code_unsafe", server["disabled_tools"])
                self.assertEqual(
                    server["tools"]["browser_navigate"]["approval_mode"], "prompt"
                )
                return Path(flags[flags.index("--user-data-dir") + 1])

            c.open_thread("thread/start", dict(config={"model": "test"}))
            first = profile()
            self.assertTrue(first.is_relative_to(tmp))
            self.assertEqual(c.call.call_args.args[1]["config"]["model"], "test")
            c.open_thread("thread/resume", dict(threadId=sid))
            self.assertEqual(first, profile())
            c.call.return_value = {"thread": {"id": str(uuid.uuid4())}}
            c.open_thread("thread/fork", dict(threadId=sid))
            self.assertNotEqual(first, profile())

    @patch.object(runtime, "edge_server", return_value=None)
    def test_missing_browser_does_not_break_normal_chat(self, _server):
        c = runtime.Runtime()
        c.call = Mock()
        c.open_thread("thread/start", {"cwd": "project"})
        c.call.assert_called_once_with(
            "thread/start",
            {"cwd": "project", "config": {"thread_unload_delay_secs": 0}},
        )
        c.attached["t"] = "model"
        with self.assertRaisesRegex(ValueError, "Node.js"):
            c.action("send", "t", dict(browser=True, text="test"))
        self.assertEqual(c.call.call_count, 1)
