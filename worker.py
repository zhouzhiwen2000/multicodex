"""One isolated read/command worker per environment, with no socket of its own."""

import base64
import json
import os
import sys
import tempfile
import time
import uuid
from pathlib import Path

from history import detail, encode, history, inventory
from runtime import Runtime, codex_command

runtime = Runtime()
uploads = {}


def discard_upload(key):
    stream, _, _ = uploads.pop(key)
    path = Path(stream.name)
    try:
        stream.close()
    finally:
        path.unlink(missing_ok=True)
        path.parent.rmdir()


def upload(data):
    """Only the target worker chooses the destination. Never accept a client path."""
    now = time.monotonic()
    for key, (_, _, touched) in list(uploads.items()):
        if now - touched > 600:
            discard_upload(key)
    key = data.get("id")
    if key is None:
        name, size = data.get("name"), data.get("size")
        if (
            not isinstance(name, str)
            or not name
            or name in (".", "..")
            or any(c in "/\\:" or ord(c) < 32 for c in name)
            or (
                os.name == "nt"
                and (
                    os.path.isreserved(name)
                    if hasattr(os.path, "isreserved")
                    else Path(name).is_reserved() or name.endswith((" ", "."))
                )
            )
        ):
            raise ValueError("附件名称无效，请重命名后重试")
        if type(size) is not int or size < 0 or len(uploads) >= 16:
            raise ValueError("附件大小无效或同时上传的文件过多")
        directory = Path(tempfile.mkdtemp(prefix="multicodex-"))
        try:
            stream = (directory / name).open("xb")
        except OSError:
            directory.rmdir()
            raise
        key = uuid.uuid4().hex
        uploads[key] = stream, size, now
    elif key not in uploads:
        raise ValueError("附件上传已过期，请重新发送")
    stream, size, _ = uploads[key]
    try:
        if data.get("cancel"):
            discard_upload(key)
            return {}
        chunk = base64.b64decode(data["chunk"], validate=True)
        if (
            data.get("offset") != stream.tell()
            or len(chunk) > 1024 * 1024
            or stream.tell() + len(chunk) > size
            or (not chunk and size)
        ):
            raise ValueError("附件分块不完整，请重新发送")
        stream.write(chunk)
        if stream.tell() == size:
            stream.close()
            del uploads[key]
            return {"path": stream.name}
        uploads[key] = stream, size, now
        return {"id": key}
    except Exception:
        if key in uploads:
            discard_upload(key)
        raise


def dispatch(data):
    op = data["op"]
    sid = data.get("sid")
    if op == "upload":
        return upload(data)
    if op == "activity":
        with runtime.lock:
            return bool(
                any(
                    time.monotonic() - touched < 600
                    for _, _, touched in uploads.values()
                )
                or runtime.active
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
        for key in list(uploads):
            discard_upload(key)
        runtime.close()


if __name__ == "__main__":
    run()
