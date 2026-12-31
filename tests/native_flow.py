"""Integration check: real CLI, disposable home and loopback-only Responses fixture."""

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


class Mock(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        self.server.effort = (json.loads(body).get("reasoning") or {}).get("effort")
        for item in json.loads(body).get("input", []):
            if item.get("type") == "function_call_output" and item.get(
                "call_id"
            ) == getattr(self.server, "question_id", ""):
                self.server.answers = json.loads(item["output"])["answers"]
        if b"input_image" in body:
            self.server.received_image = True
        if getattr(self.server, "hold", False):
            self.server.arrived.set()
            self.server.release.wait(timeout=20)
            if self.server.hold:
                return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()

        def event(kind, **values):
            v = json.dumps(dict(type=kind, **values)) + "\n\n"
            self.wfile.write(("event: " + kind + "\ndata: " + v).encode())
            self.wfile.flush()

        cid = "msg_" + uuid.uuid4().hex
        event(
            "response.created",
            response={"id": cid, "status": "in_progress", "output": []},
        )
        if not getattr(self.server, "asked", False):
            self.server.asked = True
            self.server.question_id = cid
            item = {
                "type": "function_call",
                "name": "request_user_input",
                "call_id": cid,
                "arguments": json.dumps(
                    {
                        "questions": [
                            {
                                "id": "q",
                                "header": "Test",
                                "question": "Continue?",
                                "options": [
                                    {"label": "Yes", "description": "ok"},
                                    {"label": "No", "description": "skip"},
                                ],
                            }
                        ]
                    }
                ),
            }
            event("response.output_item.added", output_index=0, item=item)
            event("response.output_item.done", output_index=0, item=item)
            event(
                "response.completed",
                response={"id": cid, "status": "completed", "output": [item]},
            )
            return
        item = {"type": "message", "id": cid, "role": "assistant", "content": []}
        event("response.output_item.added", output_index=0, item=item)
        event(
            "response.output_text.delta",
            item_id=cid,
            output_index=0,
            content_index=0,
            delta="MultiCodex fixture",
        )
        time.sleep(0.5)
        item.update(
            content=[
                {"type": "output_text", "text": "MultiCodex fixture", "annotations": []}
            ],
            status="completed",
        )
        event("response.output_item.done", output_index=0, item=item)
        event(
            "response.completed",
            response={
                "id": cid,
                "status": "completed",
                "output": [item],
                "usage": {"input_tokens": 5, "output_tokens": 5, "total_tokens": 10},
            },
        )


root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
mock = ThreadingHTTPServer(("127.0.0.1", 0), Mock)
threading.Thread(target=mock.serve_forever, daemon=True).start()
(root / ".tmp").mkdir(exist_ok=True)
t = tempfile.TemporaryDirectory(
    dir=Path.home(), prefix=".mc-", ignore_cleanup_errors=True
)
dir = Path(t.name)
home = dir / "home"
home.mkdir()
work = dir / "work"
work.mkdir()
os.environ["CODEX_HOME"] = str(home)
if os.name == "nt":
    os.environ["LOCALAPPDATA"] = str(dir / "local")
for k in list(os.environ):
    if k.startswith(("OPENAI", "CODEX_")) and k != "CODEX_HOME":
        os.environ.pop(k)
(home / "config.toml").write_text(f"""model_provider = "fixture"
model = "gpt-5.4"
approval_policy = "on-request"
sandbox_mode = "read-only"
[model_providers.fixture]
name = "fixture"
base_url = "http://127.0.0.1:{mock.server_port}/v1"
wire_api = "responses"
requires_openai_auth = false
[analytics]
enabled = false
""")
from history import history, inventory
from runtime import Runtime


def until(check):
    end = time.monotonic() + 12
    while time.monotonic() < end:
        if check():
            return
        time.sleep(0.05)
    raise AssertionError("Expected CLI event did not arrive")


c = Runtime()
mock.arrived = threading.Event()
mock.release = threading.Event()
try:
    png = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAACAAAAAgCAIAAAD8GO2jAAAAJ0lEQVR4nO3NsQkAAAgDsJ7v1/YKByGQPcnsLYFAIBAIBAKBQPAlKPuJHFtkK2e7AAAAAElFTkSuQmCC"
    r = c.action(
        "sendWithPermissions",
        "",
        dict(
            cwd=str(work),
            text="offline test",
            mode="plan",
            effort="high",
            images=[png],
            permission="read-only",
        ),
    )
    sid = r["new"]["id"]
    until(lambda: c.snapshot(sid).get("prompts"))
    assert mock.effort == "high", mock.effort
    prompt = c.snapshot(sid)["prompts"][0]
    assert prompt["method"] == "item/tool/requestUserInput"
    assert c.action("detach", sid, {})["status"] == "confirmIdle"
    assert c.snapshot(sid)["prompts"][0]["key"] == prompt["key"]
    # Exercise the same option submission as the desktop, through to the model input.
    submit = """
    import { submittedAnswers } from './src/answers.ts'
    import { readFileSync } from 'node:fs'
    const prompt = JSON.parse(readFileSync(0, 'utf8'))
    const choice = prompt.questions[0].options[0].label
    console.log(JSON.stringify(submittedAnswers(prompt, 'accept', {q: choice})))
    """
    answers = json.loads(
        subprocess.check_output(
            ["node", "--input-type=module", "-e", submit],
            cwd=root,
            input=json.dumps(prompt).encode(),
        )
    )
    c.action(
        "answer",
        sid,
        {"key": prompt["key"], "choice": "accept", "answers": answers},
    )
    until(lambda: c.snapshot(sid).get("delta"))
    until(lambda: not c.snapshot(sid).get("turn"))
    assert inventory()
    page = history(sid)
    assert mock.received_image
    assert mock.answers == {"q": {"answers": ["- Continue?\n- Yes"]}}
    from history import detail

    ref = next(image for row in page["rows"] for image in row["images"])
    assert detail(sid, ref)["mime"] == "image/png"
    assert any(row["text"] == "MultiCodex fixture" for row in page["rows"])
    assert not page["running"]
    assert c.snapshot(sid)["permission"] == "read-only"
    for mode in ("workspace-write", "read-only"):
        c.action("permissions", sid, {"permission": mode})
        until(lambda: c.snapshot(sid)["permission"] == mode)
    c.action("rename", sid, dict(name="fixture title"))
    until(lambda: inventory()[0]["title"] == "fixture title")
    assert c.action("detach", sid, {})["status"] == "unsubscribed"
    assert c.snapshot(sid)["detached"]
    assert c.shared
    assert history(sid)["rows"]
    other = Runtime()
    try:
        other.action("attach", sid, {})
        assert other.snapshot(sid)["connected"]
        assert not c.snapshot(sid)["connected"]
        other.action("detach", sid, {})
    finally:
        other.close()
    c.action("attach", sid, {})
    assert c.snapshot(sid)["connected"]
    assert c.action("fork", sid, {})["id"] != sid
    mock.hold = True
    c.action("send", sid, dict(text="background", mode="default"))
    until(mock.arrived.is_set)
    turn = c.snapshot(sid)["turn"]
    assert turn
    assert c.action("detach", sid, dict(turn=turn))["status"] == "unsubscribed"
    c.close()
    mock.hold = False
    mock.release.set()
    until(
        lambda: (
            sum(row["text"] == "MultiCodex fixture" for row in history(sid)["rows"])
            >= 2
        )
    )
    until(lambda: not history(sid)["running"])
    mock.arrived.clear()
    mock.release.clear()
    mock.hold = True
    c = Runtime()
    c.action("send", sid, dict(text="wait", mode="default"))
    until(mock.arrived.is_set)
    turn = c.snapshot(sid)["turn"]
    assert turn
    assert c.action("detach", sid, {})["status"] == "confirmActive"
    assert c.action("detach", sid, dict(turn=turn))["status"] == "unsubscribed"
    c.close()
    c = Runtime()
    c.action("attach", sid, {})
    assert c.snapshot(sid)["turn"] == turn, c.snapshot(sid)
    assert c.action("detach", sid, dict(whenIdle=True))["status"] == "queued"
    c.action("steer", sid, dict(turn=turn, text="follow-up"))
    c.action("interrupt", sid, dict(turn=turn))
    until(lambda: not c.snapshot(sid).get("turn"))
    mock.release.set()
    until(lambda: not history(sid)["running"])
    until(lambda: c.snapshot(sid)["detached"])
    c.action("archive", sid, {})
    until(lambda: any(x["id"] == sid and x["archived"] for x in inventory()))
    c.action("unarchive", sid, {})
    until(lambda: any(x["id"] == sid and not x["archived"] for x in inventory()))
    assert c.action("goal", sid, dict(action="get"))["goal"] is None
    mock.arrived.clear()
    mock.release.clear()
    result = c.action(
        "goal",
        "",
        dict(
            action="start",
            cwd=str(work),
            objective="offline goal",
            tokenBudget=500,
            effort="low",
        ),
    )
    gid = result["new"]["id"]
    until(mock.arrived.is_set)
    assert mock.effort == "low", mock.effort
    assert c.snapshot(gid)["goal"]["status"] == "active"
    until(
        lambda: any(
            t["id"] == gid and t["title"] == "offline goal" for t in inventory()
        )
    )
    turn = c.snapshot(gid)["turn"]
    assert turn
    assert c.action("detach", gid, dict(turn=turn))["status"] == "unsubscribed"
    c.close()
    c = Runtime()
    c.action("attach", gid, {})
    assert c.snapshot(gid)["turn"] == turn
    assert c.snapshot(gid)["goal"]["status"] == "active"
    assert c.action("goal", gid, dict(action="pause"))["goal"]["status"] == "paused"
    c.action("interrupt", gid, dict(turn=c.snapshot(gid)["turn"]))
    until(lambda: not c.snapshot(gid)["turn"])
    mock.release.set()
    c.close()
    c = Runtime()
    assert c.action("goal", gid, dict(action="get"))["goal"]["tokenBudget"] == 500
    assert not c.attached
    mock.arrived.clear()
    mock.release.clear()
    assert c.action("goal", gid, dict(action="resume"))["goal"]["status"] == "active"
    until(mock.arrived.is_set)
    c.action("goal", gid, dict(action="clear"))
    assert c.snapshot(gid)["goal"] is None
    c.action("interrupt", gid, dict(turn=c.snapshot(gid)["turn"]))
    until(lambda: not c.snapshot(gid)["turn"])
    print(
        "Passed: native start, image, question, reply, stream, rename, unattended completion, live handoff, second client, reattach, fork, steer, interrupt, archive, restore, goals"
    )
finally:
    mock.release.set()
    c.close()
    mock.shutdown()
    mock.server_close()
    from runtime import codex_command

    subprocess.run(
        codex_command() + ["app-server", "daemon", "stop"],
        capture_output=True,
        check=True,
        timeout=90,
    )
    t.cleanup()
