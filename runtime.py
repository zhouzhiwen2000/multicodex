"""Native Codex JSON-RPC client. Started only for explicit user operations."""

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import uuid
from concurrent.futures import Future, TimeoutError
from pathlib import Path

import wire
from history import encode, history, meta, raster, record

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

PERMISSIONS = {
    "read-only": ("never", {"type": "readOnly", "networkAccess": False}),
    "workspace-write": (
        "on-request",
        {
            "type": "workspaceWrite",
            "writableRoots": [],
            "networkAccess": False,
            "excludeTmpdirEnvVar": True,
            "excludeSlashTmp": True,
        },
    ),
    "danger-full-access": ("never", {"type": "dangerFullAccess"}),
}


def permission_mode(settings):
    policy = settings.get("sandboxPolicy") or settings.get("sandbox") or {}
    for mode, (approval, sandbox) in PERMISSIONS.items():
        if (
            policy.get("type") == sandbox["type"]
            and settings.get("approvalPolicy") == approval
            and not policy.get("networkAccess")
        ):
            return mode
    return "custom" if policy else None


def codex_command():
    if os.name == "nt":
        exe = shutil.which("codex.exe")
        if exe:
            return [exe]
        app = Path(os.environ["APPDATA"]) / "npm/node_modules/@openai/codex"
        if (app / "bin/codex.js").is_file() and shutil.which("node"):
            return [shutil.which("node"), str(app / "bin/codex.js")]
    else:
        path = shutil.which("codex")
        if path:
            return [path]
    raise ValueError("没有找到 Codex CLI，请在这个环境安装并登录 Codex")


def windows_runtime_args(cmd, env):
    """Use the packaged Windows runtime for the desktop's sandboxed MCP kernels."""
    if (
        os.name != "nt"
        or not (Path(cmd[0]).parent / "cua_node/bin/node_repl.exe").is_file()
    ):
        return []
    # Leave explicit user choices and CLI versions without MXC alone.
    config = Path(env.get("CODEX_HOME") or Path.home() / ".codex") / "config.toml"
    try:
        if config.is_file() and re.search(
            r"(?m)^\s*(?:features\.)?prefer_mxc\s*=", config.read_text(encoding="utf-8")
        ):
            return []
        flags = subprocess.run(
            cmd + ["features", "list"],
            env=env,
            timeout=5,
            capture_output=True,
            creationflags=NO_WINDOW,
        )
        if flags.returncode == 0 and re.search(
            rb"(?m)^prefer_mxc\s+[^\r\n]*\sfalse\s*$", flags.stdout
        ):
            return ["--enable", "prefer_mxc"]
    except (OSError, UnicodeError, subprocess.TimeoutExpired):
        pass
    return []


def ensure_daemon(cmd, env):
    """Only start the local daemon on demand. Never restart or stop it."""

    def run(action, timeout):
        return subprocess.run(
            cmd + ["app-server", "daemon", action],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            env=env,
            cwd=str(Path.home()),
            timeout=timeout,
            creationflags=NO_WINDOW,
        )

    def running():
        status = run("version", 6)
        return (
            status.returncode == 0
            and json.loads(status.stdout).get("status") == "running"
        )

    if running():
        return True
    # Older CLIs without daemon support retain the private transport.
    result = run("start", 30)
    if not running():
        if os.name == "nt" and b"no complete local package" in result.stderr:
            cli = Path(env["APPDATA"]) / "npm/node_modules/@openai/codex/bin/codex.js"
            node = shutil.which("node")
            if node and cli.is_file() and cmd != [node, str(cli)]:
                return ensure_daemon([node, str(cli)], env)
        if run("--help", 6).returncode or b"no complete local package" in result.stderr:
            return False
        raise ValueError("Codex 共享后台启动失败，请检查 codex app-server daemon start")
    return True


def edge_server():
    if os.name != "nt":
        return None
    # Source workers are loaded from a stdin bundle; frozen workers have __file__.
    root = (
        Path(__file__).resolve().parent
        if "__file__" in globals()
        else Path(sys.argv[1])
    )
    cli = root / "node_modules/@playwright/mcp/cli.js"
    node = shutil.which("node.exe", path=os.environ.get("PATH", ""))
    if not node:
        codex = shutil.which("codex.exe")
        if codex:
            node = Path(codex).parent / "cua_node/bin/node.exe"
    if not cli.is_file() or not node or not Path(node).is_file():
        return None
    return str(node), str(cli)


def with_browser(args, root, command):
    """Set up stdio only. Playwright launches its private Edge on first tool use."""
    return dict(
        args,
        config={
            **(args.get("config") or {}),
            # Connect through Microsoft's tab chooser, without changing the user's profile.
            "mcp_servers.multicodex_edge": {
                "command": command[0],
                "args": [
                    command[1],
                    "--extension",
                    "--browser",
                    "msedge",
                    "--session-name",
                    "MultiCodex " + root.name[:8],
                    "--cdp-timeout",
                    "90000",
                    "--output-dir",
                    str(root / "extension-output"),
                ],
                "tool_timeout_sec": 120,
                "disabled_tools": ["browser_run_code_unsafe"],
                "default_tools_approval_mode": "prompt",
            },
            "mcp_servers.multicodex_browser": {
                "command": command[0],
                "args": [
                    command[1],
                    "--browser",
                    "msedge",
                    "--sandbox",
                    "--user-data-dir",
                    str(root / "profile"),
                    "--output-dir",
                    str(root / "output"),
                ],
                "disabled_tools": ["browser_run_code_unsafe"],
                "tools": {"browser_navigate": {"approval_mode": "prompt"}},
            },
        },
    )


def plugin_input(text):
    """Keep the readable mention in the text and supply Codex's typed reference."""
    seen = set()
    for label, plugin_id in re.findall(
        r"\[@([^\]\r\n]{1,100})\]\(plugin://([\w.-]+@[\w.-]+)\)", text
    ):
        if plugin_id not in seen:
            seen.add(plugin_id)
            yield dict(type="mention", name=label, path="plugin://" + plugin_id)


ELICIT = "mcpServer/elicitation/request"


def plain_confirmation(params):
    schema = params.get("requestedSchema")
    return (
        params.get("mode") == "form"
        and isinstance(schema, dict)
        and schema.get("type") == "object"
        and schema.get("properties") == {}
        and not schema.get("required")
        and bool((params.get("message") or "").strip())
    )


def rpc_answer(method, params, choice, answers):
    if method == "item/tool/requestUserInput":
        if choice == "cancel":
            return {"answers": {}}
        result = {}
        for q in params["questions"]:
            answer = answers.get(q["id"])
            if not isinstance(answer, str) or not answer.strip():
                raise ValueError("请完成每个问题")
            result[q["id"]] = {"answers": [answer]}
        return {"answers": result}
    if choice not in ("accept", "decline", "cancel"):
        raise ValueError("无效的确认选项")
    if method == ELICIT:
        if choice == "accept" and not plain_confirmation(params):
            raise ValueError("请在支持该插件验证方式的客户端中完成操作")
        return {
            "action": choice,
            "content": {} if choice == "accept" else None,
            "_meta": None,
        }
    if method == "item/permissions/requestApproval":
        return {
            "permissions": params.get("permissions", {}) if choice == "accept" else {},
            "scope": "turn",
        }
    if method in (
        "item/commandExecution/requestApproval",
        "item/fileChange/requestApproval",
    ):
        return {"decision": choice}
    raise ValueError("当前客户端不支持这种请求")


class Runtime:
    def __init__(self):
        self.lock = threading.RLock()
        # Serialize automatic releases with the worker's ordinary requests.
        # The RPC reader must never wait on this lock.
        self.actions = threading.Lock()
        self.detached = set()
        self.release_when_idle = set()
        self.proc = None
        self.pending = {}
        self.requests = {}
        self.active = {}
        self.live = {}
        self.goals = {}
        self.attached = {}
        self.permissions = {}
        self.async_questions = {}
        self.shared = False

    def write(self, msg):
        with self.lock:
            if not self.proc or self.proc.poll() is not None:
                raise ValueError("Codex 连接已关闭，请确认原会话状态")
            data = encode(msg).encode()
            self.proc.stdin.write(wire.frame(data) if self.shared else data + b"\n")
            self.proc.stdin.flush()

    def call(self, method, params):
        key = str(uuid.uuid4())
        future = Future()
        with self.lock:
            self.pending[key] = (method, future)
        try:
            self.write(dict(id=key, method=method, params=params))
            return future.result(timeout=10 if method == "initialize" else 45)
        except TimeoutError:
            raise ValueError(
                "请求超时，执行结果未知。请查看会话后再操作，不会自动重发。"
            )
        finally:
            with self.lock:
                self.pending.pop(key, None)

    def ensure(self):
        if self.proc and self.proc.poll() is None:
            return
        cmd = codex_command()
        env = os.environ.copy()
        for key in (
            "CODEX_CLI_PATH",
            "CODEX_APP_SERVER_WS_URL",
            "CODEX_APP_RUNTIME_CLI_PATH",
            "CODEX_THREAD_ID",
        ):
            env.pop(key, None)
        self.shared = ensure_daemon(cmd, env)
        if not self.shared:
            cmd = cmd + windows_runtime_args(cmd, env)
        args = ["proxy"] if self.shared else ["--listen", "stdio://"]
        p = subprocess.Popen(
            cmd + ["app-server"] + args,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=env,
            cwd=str(Path.home()),
            creationflags=NO_WINDOW,
        )
        self.proc = p
        if self.shared:
            timer = threading.Timer(8, p.terminate)
            timer.start()
            try:
                wire.handshake(p)
            except Exception:
                self.close()
                raise
            finally:
                timer.cancel()
        threading.Thread(target=self.listen, args=(p,), daemon=True).start()
        try:
            self.call(
                "initialize",
                {
                    "clientInfo": {
                        "name": "multicodex",
                        "title": "MultiCodex",
                        "version": "0.2.19",
                    },
                    "capabilities": {"experimentalApi": True},
                },
            )
            self.write({"method": "initialized", "params": {}})
        except Exception:
            self.close()
            raise

    def listen(self, p):
        try:

            def pong(data):
                with self.lock:
                    p.stdin.write(wire.frame(data, 10))
                    p.stdin.flush()

            for line in wire.messages(p.stdout, pong) if self.shared else p.stdout:
                try:
                    obj = json.loads(line)
                    with self.lock:
                        if p is not self.proc:
                            return
                        self.event(obj)
                except (KeyError, TypeError, AttributeError, ValueError):
                    continue
        finally:
            with self.lock:
                if p is self.proc:
                    self.disconnect()

    def disconnect(self):
        self.proc = None
        for _, f in self.pending.values():
            if not f.done():
                f.set_exception(ValueError("Codex 已断开，操作不会自动重试"))
        for sid in self.active:
            self.live[sid] = {"error": "Codex 连接中断，请在原客户端核对进度"}
        self.requests.clear()
        self.async_questions.clear()
        self.active.clear()
        self.goals.clear()
        self.attached.clear()
        self.release_when_idle.clear()
        self.permissions.clear()

    def close(self):
        with self.lock:
            p = self.proc
            self.disconnect()
        if p:
            try:
                p.stdin.close()
                p.wait(timeout=3)
            except (OSError, subprocess.TimeoutExpired):
                p.terminate()

    def event(self, obj):
        method = obj.get("method")
        key = obj.get("id")
        if not method:
            pending = self.pending.get(key)
            if pending and not pending[1].done():
                request, f = pending
                if "error" in obj:
                    f.set_exception(
                        ValueError(
                            str(obj["error"].get("message", "Codex 拒绝了请求"))[:500]
                        )
                    )
                else:
                    result = obj.get("result") or {}
                    # A shared server doesn't replay turn/started on rejoin.
                    # Apply the turn before any subsequent completion can arrive.
                    if request == "thread/resume":
                        thread = result.get("thread") or {}
                        sid = thread.get("id")
                        self.detached.discard(sid)
                        page = result.get("initialTurnsPage") or {}
                        turns = page.get("data") or []
                        if (
                            sid
                            and (thread.get("status") or {}).get("type") == "active"
                            and turns
                            and turns[0].get("status") == "inProgress"
                            and turns[0].get("id")
                        ):
                            self.active[sid] = turns[0]["id"]
                    f.set_result(result)
            return
        p = obj.get("params") or {}
        sid = p.get("threadId") or p.get("conversationId")
        if key is not None:
            if (
                method
                in (
                    "item/tool/requestUserInput",
                    "item/commandExecution/requestApproval",
                    "item/fileChange/requestApproval",
                    "item/permissions/requestApproval",
                    ELICIT,
                )
                and sid
            ):
                self.requests[str(uuid.uuid4())] = (key, sid, method, p)
            else:
                self.write(
                    {
                        "id": key,
                        "error": {
                            "code": -32601,
                            "message": "Unsupported client request",
                        },
                    }
                )
            return
        if method == "serverRequest/resolved":
            for request_key, (request_id, owner, _, _) in list(self.requests.items()):
                if request_id == p.get("requestId"):
                    del self.requests[request_key]
                    self.maybe_release(owner)
            return
        if not sid:
            return
        if sid in self.detached:
            # Status and goal changes can be broadcast even after unsubscribe.
            return
        if method == "thread/closed":
            if sid in self.attached:
                self.forget(sid)
            return
        if method == "thread/settings/updated":
            self.permissions[sid] = permission_mode(p["threadSettings"])
            return
        if method == "thread/goal/updated":
            self.goals[sid] = p["goal"]
            self.maybe_release(sid)
            return
        if method == "thread/goal/cleared":
            self.goals.pop(sid, None)
            self.maybe_release(sid)
            return
        live = self.live.setdefault(sid, {})
        if method == "turn/started":
            self.async_questions.pop(sid, None)
            self.active[sid] = p["turn"]["id"]
            live.clear()
        elif method == "turn/completed":
            turn = p["turn"]
            if self.active.get(sid) not in (None, turn["id"]):
                return
            self.active.pop(sid, None)
            self.async_questions.pop(sid, None)
            self.requests = {k: v for k, v in self.requests.items() if v[1] != sid}
            live.clear()
            self.maybe_release(sid)
            if turn.get("error"):
                live["error"] = turn["error"].get("message", "执行失败")[:480]
        elif method == "item/agentMessage/delta":
            if live.get("item") != p.get("itemId"):
                live.update(item=p.get("itemId"), delta="")
            live["delta"] = live.get("delta", "") + p.get("delta", "")
        elif method == "item/started":
            i = p["item"]
            live["activity"] = {
                "commandExecution": "正在运行命令",
                "fileChange": "正在修改文件",
                "webSearch": "正在搜索",
                "mcpToolCall": "正在使用工具",
                "reasoning": "正在思考",
                "imageGeneration": "正在生成图片",
            }.get(i["type"], "")
        elif method == "item/completed":
            live["activity"] = ""
            item = p.get("item", {})
            if item.get("type") == "userMessage":
                self.async_questions.pop(sid, None)
            if item.get("type") == "agentMessage":
                live.pop("delta", None)
                # Only questions received on this live subscription are actionable.
                if (
                    item.get("questions")
                    and p.get("turnId")
                    and p["turnId"] == self.active.get(sid)
                ):
                    self.async_questions[sid] = dict(
                        key=str(uuid.uuid4()),
                        turn=p["turnId"],
                        call=item["id"],
                        questions=[
                            dict(
                                id=str(i),
                                question=q["title"],
                                options=[{"label": v} for v in q.get("options") or []],
                            )
                            for i, q in enumerate(item["questions"])
                        ],
                    )
        elif method == "turn/plan/updated":
            live["plan"] = p.get("plan", [])
        elif method == "thread/tokenUsage/updated":
            usage = p.get("tokenUsage") or {}
            live["usage"] = [
                usage.get("last", {}).get("totalTokens"),
                usage.get("modelContextWindow"),
            ]

    def snapshot(self, sid):
        with self.lock:
            prompts = []
            for key, (_, owner, method, p) in self.requests.items():
                if owner == sid:
                    prompts.append(
                        dict(
                            key=key,
                            method=method,
                            questions=p.get("questions", []),
                            declineOnly=method == ELICIT and not plain_confirmation(p),
                            info={
                                k: p[k]
                                for k in (
                                    "reason",
                                    "command",
                                    "cwd",
                                    "grantRoot",
                                    "permissions",
                                    "additionalPermissions",
                                    "networkApprovalContext",
                                    "message",
                                    "serverName",
                                    "title",
                                    "description",
                                )
                                if p.get(k)
                            },
                        )
                    )
                    if method == ELICIT:
                        metadata = p.get("_meta")
                        if isinstance(metadata, dict):
                            info = prompts[-1]["info"]
                            if metadata.get("tool_name"):
                                info["工具"] = metadata["tool_name"]
                            # Only forward the display values, never raw credentials or auth challenges.
                            if metadata.get("tool_params_display"):
                                info["参数"] = metadata["tool_params_display"]
            if not prompts and sid in self.async_questions:
                q = self.async_questions[sid]
                prompts.append(
                    dict(
                        key=q["key"],
                        call=q["call"],
                        method="item/tool/requestUserInput",
                        questions=q["questions"],
                        info={},
                    )
                )
            return dict(
                **self.live.get(sid, {}),
                turn=self.active.get(sid),
                prompts=prompts,
                connected=sid in self.attached,
                detached=sid in self.detached,
                detachPending=sid in self.release_when_idle,
                permission=self.permissions.get(sid),
                goal=self.goals.get(sid),
                shared=self.shared,
            )

    def answer(self, sid, data):
        with self.lock:
            prompt = self.async_questions.get(sid)
            if (
                prompt
                and prompt["key"] == data["key"]
                and prompt["turn"] == self.active.get(sid)
            ):
                if data["choice"] == "cancel":
                    self.async_questions.pop(sid)
                    return {}
                replies = []
                for i, q in enumerate(prompt["questions"]):
                    answer = data["answers"].get(q["id"], "")
                    if not answer.strip():
                        raise ValueError("请完成每个问题")
                    replies.append(
                        dict(
                            questionItemId=encode(
                                ["request_user_input_async", prompt["call"], i]
                            ),
                            question=q["question"],
                            answer=answer,
                        )
                    )
                self.async_questions.pop(sid)
            else:
                prompt = None
        if prompt:
            body = (
                "<send_user_message_question_reply>\n"
                + encode(replies)
                + "\n</send_user_message_question_reply>"
            )
            self.call(
                "turn/steer",
                dict(
                    threadId=sid,
                    expectedTurnId=prompt["turn"],
                    input=[dict(type="text", text=body, text_elements=[])],
                ),
            )
            return {}
        with self.lock:
            k = data["key"]
            if k not in self.requests or self.requests[k][1] != sid:
                raise ValueError("问题已关闭或已由其他客户端回答")
            key, _, method, p = self.requests[k]
            result = rpc_answer(method, p, data["choice"], data.get("answers", {}))
            self.write({"id": key, "result": result})
            del self.requests[k]
            self.maybe_release(sid)
        return {}

    def open_thread(self, method, args):
        # An idle private thread should release its resources on unsubscribe.
        # Shared daemons retain their own grace period for reconnecting clients.
        if not self.shared:
            args = dict(
                args,
                config={"thread_unload_delay_secs": 0, **(args.get("config") or {})},
            )
        command = edge_server()
        if not command or not os.environ.get("LOCALAPPDATA"):
            return self.call(method, args)
        # A new thread gets its id only after start. Save the random profile name,
        # never cookies or credentials. A fork always gets a separate profile.
        base = Path(os.environ["LOCALAPPDATA"]) / "MultiCodex" / "Edge"
        resume = method == "thread/resume"
        profile = uuid.uuid4().hex
        if resume:
            try:
                profile = uuid.UUID(args["threadId"]).hex
            except ValueError:
                return self.call(method, args)
            link = base / (profile + ".profile")
            if link.is_file():
                try:
                    profile = uuid.UUID(link.read_text(encoding="ascii")).hex
                except (OSError, ValueError):
                    # A stale mapping must never break a regular chat.
                    pass
        res = self.call(method, with_browser(args, base / profile, command))
        if not resume:
            sid = res["thread"]["id"]
            if re.fullmatch("[a-fA-F0-9-]{36}", sid):
                try:
                    base.mkdir(parents=True, exist_ok=True)
                    (base / (uuid.UUID(sid).hex + ".profile")).write_text(
                        profile, encoding="ascii"
                    )
                except (OSError, ValueError):
                    # The thread is live; an unwritable marker only prevents profile reuse.
                    pass
        return res

    def remember(self, res):
        t = res["thread"]
        sid = t["id"]
        with self.lock:
            self.detached.discard(sid)
            self.attached[sid] = res.get("model")
            self.permissions[sid] = permission_mode(res)
        return meta(
            dict(
                id=sid,
                cwd=t.get("cwd"),
                name=t.get("name"),
                title=t.get("preview"),
                updated_at=t.get("updatedAt"),
                model=res.get("model"),
            )
        )

    def forget(self, sid):
        with self.lock:
            self.detached.add(sid)
            self.release_when_idle.discard(sid)
            for state in (
                self.attached,
                self.permissions,
                self.active,
                self.live,
                self.goals,
                self.async_questions,
            ):
                state.pop(sid, None)
            self.requests = {k: v for k, v in self.requests.items() if v[1] != sid}

    def pending_input(self, sid):
        return sid in self.async_questions or any(
            owner == sid for _, owner, _, _ in self.requests.values()
        )

    def needs_attention(self, sid):
        return (
            self.pending_input(sid)
            or (self.goals.get(sid) or {}).get("status") == "active"
        )

    def maybe_release(self, sid):
        if (
            sid in self.release_when_idle
            and sid not in self.active
            and not self.needs_attention(sid)
        ):
            # Never block the reader on the response to its own RPC.
            threading.Thread(target=self.release_idle, args=(sid,), daemon=True).start()

    def release_idle(self, sid):
        with self.actions:
            with self.lock:
                if (
                    sid not in self.release_when_idle
                    or sid in self.active
                    or self.needs_attention(sid)
                ):
                    return
            try:
                self.detach(sid, {"whenIdle": True})
            except (ValueError, OSError) as exc:
                with self.lock:
                    self.release_when_idle.discard(sid)
                    self.live.setdefault(sid, {})["error"] = "自动断开未完成：" + str(
                        exc
                    )

    def detach(self, sid, data):
        with self.lock:
            if sid not in self.attached:
                return {"status": "notSubscribed"}
            if data.get("cancel"):
                self.release_when_idle.discard(sid)
                return {"status": "cancelled"}
            turn = self.active.get(sid)
            goal = (self.goals.get(sid) or {}).get("status") == "active"
            if self.pending_input(sid) or (
                (turn or goal) and (not self.shared or data.get("whenIdle"))
            ):
                if not data.get("whenIdle"):
                    return {"status": "confirmIdle"}
                self.release_when_idle.add(sid)
                return {"status": "queued"}
            token = turn or ("goal" if goal else None)
            if token and data.get("turn") != token:
                return {"status": "confirmActive", "turn": token}
        # Do not call ensure()/attach() here. Acting on a detached session
        # must never load the thread or start a replacement process.
        try:
            result = self.call("thread/unsubscribe", {"threadId": sid})
        except ValueError as exc:
            if any(
                msg in str(exc).lower()
                for msg in ("method not found", "unknown method", "unsupported method")
            ):
                raise ValueError(
                    "当前 Codex CLI 不支持按会话断开，请更新目标环境的 CLI"
                ) from exc
            raise
        if result.get("status") not in ("unsubscribed", "notSubscribed", "notLoaded"):
            raise ValueError("Codex 未确认断开，请刷新后检查连接状态")
        self.forget(sid)
        return result

    def loaded_here(self, sid):
        if not self.shared:
            return False
        cursor = None
        while True:
            page = self.call("thread/loaded/list", {"cursor": cursor})
            if sid in page["data"]:
                return True
            cursor = page.get("nextCursor")
            if not cursor:
                return False

    def attach(self, sid):
        if sid in self.attached:
            return
        r = record(sid)
        if r.get("archived"):
            raise ValueError("请先取消归档")
        self.ensure()
        if history(sid).get("running") and not self.loaded_here(sid):
            raise ValueError("原客户端可能仍在执行任务，请等它结束，或从此会话创建分支")
        args = {"threadId": sid, "excludeTurns": True}
        if self.shared:
            args["initialTurnsPage"] = {"limit": 1}
        res = self.open_thread("thread/resume", args)
        t = res["thread"]
        if t["id"] != sid:
            raise ValueError("恢复后的会话不一致，已取消发送")
        if (
            r.get("model_provider") and t.get("modelProvider") != r["model_provider"]
        ) or t.get("canAcceptDirectInput") is False:
            # A successful resume already subscribed us, even if we can't send.
            self.call("thread/unsubscribe", {"threadId": sid})
            self.forget(sid)
            if t.get("canAcceptDirectInput") is False:
                raise ValueError("原客户端暂不允许直接输入")
            raise ValueError("恢复后的提供商不一致，已取消发送")
        self.remember(res)
        if self.shared:
            # A resumed thread may already have a goal without an update event.
            try:
                self.goal(sid, {"action": "get"})
            except ValueError:
                pass  # Older servers do not implement thread/goal/get.

    def start(self, data):
        cwd = Path(data.get("cwd") or Path.home()).expanduser()
        if not cwd.is_absolute() or not cwd.is_dir():
            raise ValueError("项目文件夹不存在，请使用目标环境的绝对路径")
        self.ensure()
        args = {"cwd": str(cwd)}
        mode = data.get("permission")
        if mode:
            if mode not in PERMISSIONS:
                raise ValueError("未知权限模式")
            args.update(sandbox=mode, approvalPolicy=PERMISSIONS[mode][0])
        if data.get("model"):
            args["model"] = data["model"]
        res = self.open_thread("thread/start", args)
        if mode and permission_mode(res) != mode:
            raise ValueError("Codex 未采用所选权限，未发送任务")
        return self.remember(res)

    def goal(self, sid, data):
        action = data["action"]
        if action == "get":
            if sid not in self.attached:
                record(sid)
            self.ensure()
            res = self.call("thread/goal/get", {"threadId": sid})
        else:
            args = {"origin": "user"}
            if action == "start":
                objective = data.get("objective", "").strip()
                if not objective:
                    raise ValueError("请填写会话目标")
                budget = data.get("tokenBudget")
                if budget is not None and (
                    type(budget) is not int or budget < 1 or budget > 2**53 - 1
                ):
                    raise ValueError("Token 预算应为正整数")
                args.update(objective=objective, tokenBudget=budget, status="active")
            elif action in ("pause", "resume"):
                args["status"] = "paused" if action == "pause" else "active"
            elif action != "clear":
                raise ValueError("未知目标操作")
            new = None
            if not sid and action == "start":
                new = self.start(data)
                sid = new["id"]
            else:
                self.attach(sid)
            if action in ("start", "resume") and data.get("effort"):
                settings = {"threadId": sid, "effort": data["effort"]}
                if data.get("model"):
                    settings["model"] = data["model"]
                self.call("thread/settings/update", settings)
            args["threadId"] = sid
            if action == "clear":
                self.call("thread/goal/clear", args)
                res = {"goal": None}
            else:
                # Activating a goal already starts its turn. Never send it twice.
                res = self.call("thread/goal/set", args)
            if new:
                # A goal-only thread has no user message for the sidebar title.
                new["title"] = " ".join(objective.split())[:80]
                res["new"] = new
                try:
                    self.call(
                        "thread/name/set", {"threadId": sid, "name": new["title"]}
                    )
                except ValueError:
                    res["warning"] = "目标已启动，自动命名失败，请手动重命名"
        with self.lock:
            self.goals[sid] = res["goal"]
            self.maybe_release(sid)
        return res

    def action(self, op, sid, data):
        with self.actions:
            return self._action(op, sid, data)

    def _action(self, op, sid, data):
        if op == "detach":
            return self.detach(sid, data)
        # Separate operations keep older workers from silently ignoring the choice.
        if op in ("sendWithPermissions", "goalWithPermissions", "permissions"):
            mode = data.get("permission")
            if mode not in PERMISSIONS:
                raise ValueError("未知权限模式")
            if op == "permissions":
                self.attach(sid)
                if sid in self.active:
                    raise ValueError("请等当前任务结束后再更改权限")
                approval, sandbox = PERMISSIONS[mode]
                self.call(
                    "thread/settings/update",
                    {
                        "threadId": sid,
                        "approvalPolicy": approval,
                        "sandboxPolicy": sandbox,
                    },
                )
                return {}
            if sid:
                raise ValueError("请先设置当前会话的权限")
            op = "send" if op == "sendWithPermissions" else "goal"
        if op == "goal":
            return self.goal(sid, data)
        if op == "answer":
            return self.answer(sid, data)
        if op == "interrupt":
            with self.lock:
                turn = self.active.get(sid)
            if not turn or turn != data.get("turn"):
                raise ValueError("任务状态已改变")
            self.call("turn/interrupt", {"threadId": sid, "turnId": turn})
            return {}
        if op == "plugins":
            self.ensure()
            cwd = data.get("cwd")
            options = {"cwds": [cwd]} if cwd and Path(cwd).is_absolute() else {}
            try:
                result = self.call("plugin/installed", options)
            except ValueError as exc:
                if not any(
                    s in str(exc).lower()
                    for s in (
                        "method not found",
                        "unknown method",
                        "unsupported method",
                    )
                ):
                    raise
                result = self.call("plugin/list", options)
            plugins = {}
            for marketplace in result.get("marketplaces", []):
                for item in marketplace.get("plugins", []):
                    if not item.get("installed") or not item.get("id"):
                        continue
                    ui = item.get("interface") or {}
                    ident = item["id"]
                    plugins[ident] = dict(
                        id=ident,
                        name=item["name"],
                        label=ui.get("displayName") or item["name"],
                        description=ui.get("shortDescription") or marketplace["name"],
                        enabled=bool(
                            item.get("enabled")
                            and not item.get("disabledReason")
                            and item.get("availability") != "DISABLED_BY_ADMIN"
                        ),
                    )
            return sorted(
                plugins.values(),
                key=lambda p: (not p["enabled"], p["label"].casefold()),
            )
        if op == "models":
            self.ensure()
            models = self.call("model/list", {"limit": 100}).get("data", [])
            return [
                dict(
                    name=m["model"],
                    label=m.get("displayName"),
                    efforts=[
                        e["reasoningEffort"]
                        for e in m.get("supportedReasoningEfforts", [])
                    ],
                )
                for m in models
            ]
        if op in ("rename", "archive", "unarchive", "fork"):
            record(sid)
            self.ensure()
            if sid in self.active or (op == "archive" and history(sid).get("running")):
                raise ValueError("任务正在执行，请等待完成")
            args = {"threadId": sid}
            if op == "rename":
                args["name"] = data["name"].strip()[:160]
                if not args["name"]:
                    raise ValueError("名称不能为空")
            if op == "fork":
                args["excludeTurns"] = True
                return self.remember(self.open_thread("thread/fork", args))
            self.call("thread/" + ("name/set" if op == "rename" else op), args)
            if op == "archive":
                self.forget(sid)
            return {}
        if op == "attach":
            self.attach(sid)
            return {}
        if op not in ("send", "steer", "compact"):
            raise ValueError("未知操作")
        text = data.get("text", "").strip()
        inputs = [{"type": "text", "text": text, "text_elements": []}] if text else []
        inputs.extend(plugin_input(text))
        for image in data.get("images", []):
            raw = image.split(",", 1)[1]
            mime, _ = raster(raw)
            inputs.append({"type": "image", "url": f"data:{mime};base64,{raw}"})
        if op != "compact" and not inputs:
            raise ValueError("请先输入消息")
        browser_mode = data.get("browser")
        if browser_mode and browser_mode not in ("extension", "isolated", True):
            raise ValueError("未知的浏览器模式")
        if browser_mode and not edge_server():
            raise ValueError("浏览器需要 Windows 版 MultiCodex、Edge 和 Node.js 20+")
        new = None
        if not sid and op == "send":
            new = self.start(data)
            sid = new["id"]
        else:
            self.attach(sid)
        args = {"threadId": sid}
        if op == "compact":
            self.call("thread/compact/start", args)
            return {}
        if browser_mode:
            # Legacy clients used True for a private window. Never redirect them into a signed-in profile.
            server_name = (
                "multicodex_edge"
                if browser_mode == "extension"
                else "multicodex_browser"
            )
            servers = self.call(
                "mcpServerStatus/list",
                dict(threadId=sid, serverName=server_name),
            )
            browser = next(
                (s for s in servers.get("data", []) if s["name"] == server_name),
                {},
            )
            if "browser_navigate" not in (browser.get("tools") or {}):
                if browser_mode == "extension":
                    raise ValueError(
                        "当前会话未加载 Edge 扩展工具。请检查 Node.js 和 MCP 策略，或使用 /isolated。"
                    )
                raise ValueError(
                    "当前会话的 Playwright MCP 未连接，请检查 Node.js 和 Codex 的 MCP 策略"
                )
        args["input"] = inputs
        if op == "steer":
            if not self.active.get(sid) or data.get("turn") != self.active.get(sid):
                raise ValueError("原任务已结束，请重新确认消息")
            self.call("turn/steer", dict(args, expectedTurnId=data["turn"]))
        else:
            if self.active.get(sid):
                raise ValueError("已有任务正在运行")
            for k in ("model", "effort"):
                if data.get(k):
                    args[k] = data[k]
            if data.get("mode") in ("plan", "default"):
                model = args.get("model") or self.attached[sid]
                if model:
                    args["collaborationMode"] = {
                        "mode": data["mode"],
                        "settings": {
                            "model": model,
                            "reasoning_effort": args.get("effort"),
                            "developer_instructions": None,
                        },
                    }
            res = self.call("turn/start", args)
            if res["turn"]["status"] == "failed":
                raise ValueError("Codex 启动任务失败")
        return {"new": new}
