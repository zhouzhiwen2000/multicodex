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


def valid_leaf(name):
    if not isinstance(name, str) or not name or name in (".", ".."):
        return False
    if any(c in "/\\:" or ord(c) < 32 for c in name):
        return False
    if os.name != "nt":
        return True
    if hasattr(os.path, "isreserved"):
        return not os.path.isreserved(name)
    return not Path(name).is_reserved() and not name.endswith((" ", "."))


def upload(data):
    """Only the target worker chooses the destination. Never accept a client path."""
    now = time.monotonic()
    for key, (_, _, touched) in list(uploads.items()):
        if now - touched > 600:
            discard_upload(key)
    key = data.get("id")
    if key is None:
        name, size = data.get("name"), data.get("size")
        if not valid_leaf(name):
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


def project_folder(data):
    raw = data.get("path", "")
    if not isinstance(raw, str) or not raw or "\x00" in raw:
        raise ValueError("请填写文件夹路径")
    if raw == "~" or raw.startswith("~/"):
        raw = str(Path.home()) + raw[1:]
    folder = Path(raw)
    if not folder.is_absolute() or (
        os.name == "nt" and raw.replace("\\", "/").startswith("//")
    ):
        raise ValueError("请使用当前环境的本地绝对路径")
    if not folder.is_dir():
        raise ValueError("文件夹不存在或无法访问")
    folder = folder.resolve(strict=True)
    if data["op"] == "projectFolders":
        with os.scandir(folder) as entries:
            names = sorted(
                (e.name for e in entries if not e.name.startswith(".") and e.is_dir()),
                key=str.casefold,
            )
        return dict(path=str(folder), parent=str(folder.parent), folders=names)
    if data["op"] == "createProject":
        name = data.get("name")
        if not valid_leaf(name) or name != name.strip():
            raise ValueError("请输入有效的项目名称，不能包含路径或首尾空格")
        folder = folder / name
        try:
            folder.mkdir()
        except FileExistsError:
            raise ValueError(
                "同名文件或文件夹已存在，请更换名称或打开已有文件夹"
            ) from None
        except PermissionError:
            raise ValueError("没有在此位置创建项目的权限") from None
    return str(folder)


def dispatch(data):
    op = data["op"]
    sid = data.get("sid")
    if op == "upload":
        return upload(data)
    if op in ("projectFolders", "createProject", "openProject"):
        return project_folder(data)
    if op == "activity":
        with runtime.lock:
            return bool(
                any(
                    time.monotonic() - touched < 600
                    for _, _, touched in uploads.values()
                )
                or runtime.active
                or runtime.release_when_idle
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
        items = inventory()
        with runtime.lock:
            return {
                "items": items,
                "cli": available,
                "home": str(Path.home()),
                "busy": list(runtime.active),
                "attached": list(runtime.attached),
                "detachPending": list(runtime.release_when_idle),
                "waiting": list(
                    {v[1] for v in runtime.requests.values()}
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
