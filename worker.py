"""One isolated read/command worker per environment, with no socket of its own."""

import json
import sys
from pathlib import Path

from history import detail, encode, history, inventory
from runtime import Runtime, codex_command

runtime = Runtime()


def dispatch(data):
    op = data["op"]
    sid = data.get("sid")
    if op == "activity":
        with runtime.lock:
            return bool(
                runtime.active
                or runtime.requests
                or runtime.async_questions
                or any(
                    sid in runtime.attached and goal and goal.get("status") == "active"
                    for sid, goal in runtime.goals.items()
                )
            )
    if op == "list":
        try:
            codex_command()
            available = True
        except ValueError:
            available = False
        return {
            "items": inventory(),
            "cli": available,
            "home": str(Path.home()),
            "busy": list(runtime.active),
            "waiting": list(
                {v[1] for v in list(runtime.requests.values())}
                | set(runtime.async_questions)
            ),
        }
    if op == "probe":
        import subprocess

        result = subprocess.run(
            codex_command() + ["--version"], capture_output=True, timeout=10
        )
        if result.returncode or b"codex" not in result.stdout.lower():
            raise ValueError(
                "找到了 Codex，但无法运行，请检查 Linux 登录环境和 Node.js 路径"
            )
        return {"home": str(Path.home()), "count": len(inventory())}
    if op == "history":
        try:
            page = history(sid, data.get("before"), data.get("revision"))
        except ValueError:
            if sid not in runtime.attached:
                raise
            page = {"rows": [], "before": 0, "revision": ""}
        return dict(page, live=runtime.snapshot(sid))
    if op == "detail":
        return detail(sid, data["key"], data.get("thumbnail", False))
    return runtime.action(op, sid, data)


def run():
    try:
        for line in sys.stdin.buffer:
            try:
                req = json.loads(line)
                result = {"ok": True, "value": dispatch(req)}
            except Exception as e:
                result = {"ok": False, "error": str(e)[:500]}
            sys.stdout.buffer.write((encode(result) + "\n").encode("utf-8", "replace"))
            sys.stdout.buffer.flush()
    finally:
        runtime.close()


if __name__ == "__main__":
    run()
