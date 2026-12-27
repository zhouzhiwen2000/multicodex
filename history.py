"""Read-only, host-side Codex history projection. No raw rollouts cross SSH."""

import base64
import hashlib
import json
import mmap
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
from contextlib import closing, contextmanager, nullcontext
from functools import lru_cache
from pathlib import Path

HOME = (
    Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").expanduser().resolve()
)
INDEX = {}
TAG = os.urandom(32)


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def compact(value, size=140):
    return " ".join(str(value or "").split())[:size]


def safe_file(value):
    if not value:
        return
    path = Path(str(value).removeprefix("\\\\?\\") if os.name == "nt" else value)
    if (
        os.name == "nt"
        and str(path).startswith("\\\\")
        and not str(path).startswith("\\\\?\\")
    ):
        return
    path = path.resolve()
    if path.suffix == ".jsonl" and any(
        d in path.parents for d in (HOME / "sessions", HOME / "archived_sessions")
    ):
        return path


def inventory():
    records = {}
    if HOME.is_dir():
        dbs = sorted(
            HOME.glob("state_[0-9]*.sqlite"),
            key=lambda p: int(p.stem.split("_")[-1]),
            reverse=True,
        )
        if dbs:
            with closing(
                sqlite3.connect(dbs[0].as_uri() + "?mode=ro", uri=True, timeout=2)
            ) as db:
                db.row_factory = sqlite3.Row
                columns = {r[1] for r in db.execute("pragma table_info(threads)")}
                names = "id name title cwd updated_at archived model reasoning_effort source rollout_path git_branch is_pinned agent_role originator tokens_used has_user_event first_user_message model_provider".split()
                query = (
                    "SELECT "
                    + ",".join(k for k in names if k in columns)
                    + " FROM threads ORDER BY updated_at DESC"
                )
                for row in db.execute(query):
                    t = dict(row)
                    if not t.get("has_user_event", True) and not (
                        t.get("title") or t.get("name")
                    ):
                        continue
                    if "subagent" in str(t.get("source", "")).lower() or t.get(
                        "agent_role"
                    ):
                        continue
                    records[t["id"]] = t
        if not dbs:
            # Older CLI installations without a SQLite index.
            for root in ("sessions", "archived_sessions"):
                for f in (HOME / root).rglob("rollout-*.jsonl"):
                    try:
                        with f.open("rb") as stream:
                            t = json.loads(stream.readline(1024 * 1024))["payload"]
                        if "subagent" not in str(t.get("source", "")).lower():
                            records[t["id"]] = dict(
                                t,
                                rollout_path=str(f),
                                updated_at=int(f.stat().st_mtime),
                                archived=root == "archived_sessions",
                            )
                    except (OSError, ValueError, KeyError):
                        continue
    index = HOME / "session_index.jsonl"
    if index.is_file():
        with index.open("rb") as stream:
            for line in stream:
                try:
                    v = json.loads(line)
                    if v.get("id") in records and v.get("thread_name"):
                        records[v["id"]]["name"] = v["thread_name"]
                except (ValueError, AttributeError):
                    pass
    INDEX.clear()
    INDEX.update(records)
    return [meta(t) for t in records.values()]


def meta(t):
    cwd = str(t.get("cwd") or "").removeprefix("\\\\?\\")
    name = compact(t.get("name") or t.get("title") or t.get("first_user_message"))
    if name.startswith(
        ("# AGENTS.md", "<environment_context>", "<permissions", "<app-context>")
    ):
        name = ""
    return dict(
        id=t["id"],
        title=name or "未命名会话",
        cwd=cwd,
        project=re.split(r"[/\\]", cwd.rstrip("/\\"))[-1] or cwd or "无项目",
        updated=t.get("updated_at") or 0,
        archived=bool(t.get("archived")),
        model=t.get("model"),
        branch=t.get("git_branch"),
        effort=t.get("reasoning_effort"),
        pinned=bool(t.get("is_pinned")),
        source=t.get("source", "cli"),
    )


def record(sid):
    if sid not in INDEX:
        inventory()
    if sid not in INDEX:
        raise ValueError("未在此环境找到会话，请刷新列表")
    return INDEX[sid]


def path_for(sid):
    path = safe_file(record(sid).get("rollout_path"))
    if not path or not path.is_file():
        raise ValueError("这条会话的本地记录不可用，请刷新或检查原始文件")
    return path


def start_offset(f, end):
    # Scan backward in blocks. Never split a line, even if it contains a large image.
    pos, carry, count = end, b"", 0
    while pos > 0:
        start = max(0, pos - 262144)
        f.seek(start)
        buf = f.read(pos - start) + carry
        lines = buf.splitlines(keepends=True)
        carry = lines.pop(0) if start and lines else b""
        offset = start + len(buf)
        for line in reversed(lines):
            offset -= len(line)
            if b'"task_started"' in line[:300]:
                try:
                    if json.loads(line)["payload"].get("type") == "task_started":
                        count += 1
                except (ValueError, KeyError, AttributeError):
                    pass
            if count >= 6 or end - offset >= 12 * 1024 * 1024:
                return offset
        pos = start
    return 0


def media(value):
    """Yield only known inline image blocks. No path/URL supplied by a client is opened."""
    if isinstance(value, list):
        for part in value:
            yield from media(part)
    elif isinstance(value, dict):
        if value.get("type") in (
            "image_generation_call",
            "imageGeneration",
        ) and isinstance(value.get("result"), str):
            yield value["result"]
        if str(value.get("type", "")).lower() in (
            "image",
            "input_image",
            "inputimage",
            "output_image",
            "image_url",
        ):
            url = value.get("image_url") or value.get("imageUrl") or value.get("url")
            if isinstance(url, dict):
                url = url.get("url")
            if (
                isinstance(url, str)
                and url.startswith("data:image/")
                and ";base64," in url[:80]
            ):
                yield url.split(",", 1)[1]
            elif isinstance(value.get("data"), str):
                yield value["data"]
        for key in ("output", "content", "contentItems", "result", "images", "image"):
            yield from media(value.get(key))


def plain(value):
    if isinstance(value, list):
        return "\n".join(
            plain(i)
            for i in value
            if isinstance(i, (str, dict))
            and (
                isinstance(i, str)
                or i.get("type") in ("text", "input_text", "output_text", "inputText")
            )
        )
    if isinstance(value, dict):
        return str(value.get("text") or "")
    return value if isinstance(value, str) else ""


def ref(sid, off, kind):
    token = hashlib.blake2s(
        f"{sid}/{off}/{kind}".encode(), key=TAG, digest_size=12
    ).hexdigest()
    return f"{off}.{kind}.{token}"


def result_text(v):
    if v.get("type") in ("FileChange", "fileChange"):
        changes = v.get("changes") or {}
        if isinstance(changes, dict):
            return "\n\n".join(
                str(path)
                + "\n"
                + str(
                    c.get("unified_diff", c.get("content", encode(c)))
                    if isinstance(c, dict)
                    else c
                )
                for path, c in changes.items()
            )
        return "\n\n".join(
            f"{c.get('path', '')}\n{c.get('diff', '')}"
            for c in changes
            if isinstance(c, dict)
        )
    cmd = v.get("command") or v.get("arguments") or ""
    if isinstance(cmd, list):
        cmd = " ".join(map(str, cmd))
    output = (
        v.get("aggregated_output")
        or v.get("aggregatedOutput")
        or v.get("output")
        or v.get("result")
        or v.get("stdout")
        or v.get("stderr")
        or ""
    )
    if isinstance(output, dict):
        output = output.get("content", output)
    text = (
        plain(output)
        if not isinstance(output, dict)
        else json.dumps(output, ensure_ascii=False, indent=2)
    )
    return (str(cmd) + "\n\n" + text).strip()


def raster(b64):
    data = base64.b64decode(b64, validate=True)
    for header, kind in [
        (b"\x89PNG\r\n\x1a\n", "png"),
        (b"\xff\xd8\xff", "jpeg"),
        (b"GIF8", "gif"),
        (b"RIFF", "webp"),
    ]:
        if data.startswith(header) and (kind != "webp" or data[8:12] == b"WEBP"):
            return "image/" + kind, data
    raise ValueError("不支持此图片格式")


def image_groups(stream):
    """Pair ImageView events with the images in the same tool result, in order."""
    pending = []
    offset = 0
    for line in stream:
        start, offset = offset, offset + len(line)
        if not pending and b'"ImageView"' not in line[:512]:
            continue
        try:
            event = json.loads(line)
            payload = event["payload"]
            kind = payload.get("type")
            item = payload.get("item") or {}
            if event["type"] == "event_msg" and kind == "item_completed":
                if item.get("type") == "ImageView":
                    pending.append(item["id"])
                    continue
                if item.get("type") in ("CommandExecution", "FileChange", "Extension"):
                    continue
            if event["type"] == "token_usage_record":
                continue
            if event["type"] == "response_item":
                if kind == "function_call":
                    continue
                if pending and kind in (
                    "function_call_output",
                    "custom_tool_call_output",
                ):
                    images = list(media(payload))
                    if len(images) == len(pending):
                        yield start, pending, images
        except (ValueError, KeyError, AttributeError, TypeError):
            pass
        # Never borrow a later output across a turn, message, or ambiguous result.
        pending = []


@contextmanager
def image_stream(path):
    if path.suffix != ".zst":
        with path.open("rb") as stream:
            yield stream
        return
    exe = shutil.which("zstd")
    if not exe:
        raise ValueError("此环境缺少 zstd，无法读取压缩会话中的图片")
    with subprocess.Popen(
        [exe, "-qdc", "--", str(path)],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ) as proc:
        yield proc.stdout
        if proc.wait():
            raise ValueError("会话图片解压失败")


@lru_cache(maxsize=2)
def image_index(path, size, mtime_ns):
    # Plain rollouts are seekable. For archives, spool only the images on the
    # originating host, so a page of thumbnails needs a single decompression.
    positions = {}
    archive = tempfile.TemporaryFile if path.suffix == ".zst" else nullcontext
    with archive() as spool, image_stream(path) as stream:
        for offset, ids, images in image_groups(stream):
            for i, key in enumerate(ids):
                if spool is None:
                    positions[key] = (offset, i)
                else:
                    start = spool.tell()
                    spool.write(images[i].encode())
                    positions[key] = (start, spool.tell())
        if spool is not None and spool.tell():
            spool.flush()
            return positions, mmap.mmap(spool.fileno(), 0, access=mmap.ACCESS_READ)
    return positions, None


def saved_image(sid, item_id):
    source = record(sid).get("rollout_path") or ""
    path = safe_file(source.removesuffix(".zst"))
    if path and not path.is_file():
        path = path.with_suffix(".jsonl.zst")
        if path.is_symlink():
            path = None
    if not path or not path.is_file():
        raise ValueError("找不到此会话的图片记录")
    stat = path.stat()
    positions, archive = image_index(path, stat.st_size, stat.st_mtime_ns)
    if item_id not in positions:
        raise ValueError("会话中没有可匹配的图片副本")
    offset, index = positions[item_id]
    if archive is not None:
        return archive[offset:index]
    with path.open("rb") as stream:
        stream.seek(offset)
        return list(media(json.loads(stream.readline())["payload"]))[index]


def detail(sid, key, thumbnail=False):
    import hmac

    off, kind, _ = key.split(".")
    if not hmac.compare_digest(key, ref(sid, int(off), kind)):
        raise ValueError("内容引用已过期，请刷新会话")
    if int(off) < 0:
        with closing(history_db()) as db:
            item = db.execute(
                "SELECT item_json FROM thread_items WHERE thread_id=? AND rollout_ordinal=?",
                (sid, -int(off) - 1),
            ).fetchone()
            if not item:
                raise ValueError("内容不存在")
            v = json.loads(item[0])
    else:
        with path_for(sid).open("rb") as f:
            f.seek(int(off))
            payload = json.loads(f.readline())["payload"]
        v = payload.get("item") or payload
    if kind == "tool":
        return {"text": result_text(v)}
    saved = False
    if kind == "file":
        path = picture_path(sid, v)
        try:
            if not path:
                raise ValueError("原图已移动或超出项目目录")
            mime, raw = raster(base64.b64encode(path.read_bytes()))
        except (OSError, ValueError):
            if v.get("type") != "imageView" or not v.get("id"):
                raise
            mime, raw = raster(saved_image(sid, v["id"]))
            saved = True
    else:
        mime, raw = raster(list(media(v))[int(kind)])
    if thumbnail:
        try:
            import io

            from PIL import Image

            with Image.open(io.BytesIO(raw)) as im:
                if im.width * im.height < 40000000:
                    im.thumbnail((480, 340))
                    dst = io.BytesIO()
                    im.convert("RGB").save(dst, format="JPEG", quality=82)
                    mime, raw = "image/jpeg", dst.getvalue()
        except Exception:
            pass
    return {"mime": mime, "data": base64.b64encode(raw).decode(), "saved": saved}


def project(sid, off, row):
    payload = row.get("payload") or {}
    if not isinstance(payload, dict):
        return
    kind = payload.get("type")
    v = payload.get("item") or payload
    if not isinstance(v, dict):
        return
    item = v.get("type")
    stamp = row.get("timestamp")
    out = dict(key=str(off), time=stamp, images=[])
    if row.get("type") == "event_msg":
        if kind in (
            "task_started",
            "task_complete",
            "turn_aborted",
            "turn_complete",
            "task_failed",
        ):
            return dict(
                out,
                role="state",
                text=kind,
                turn=payload.get("turn_id"),
                duration=payload.get("duration_ms"),
            )
        if kind in ("user_message", "agent_message"):
            return dict(
                out,
                role="user" if kind == "user_message" else "assistant",
                text=payload.get("message", ""),
            )
        if kind != "item_completed":
            return
        if item in ("UserMessage", "AgentMessage", "Plan"):
            text = plain(v.get("content")) or v.get("text", "")
            out.update(
                role="user" if item == "UserMessage" else "assistant",
                text=text,
                phase=v.get("phase"),
            )
        elif item == "CommandExecution":
            cmd = v.get("command") or []
            cmd = cmd[-1] if isinstance(cmd, list) and cmd else cmd
            out.update(
                role="tool",
                text=compact(cmd, 180) or "运行命令",
                status=v.get("status"),
                tool="command",
            )
        elif item == "FileChange":
            changes = v.get("changes") or {}
            paths = (
                list(changes)
                if isinstance(changes, dict)
                else [c.get("path", "") for c in changes if isinstance(c, dict)]
            )
            out.update(
                role="tool",
                text="修改 " + (", ".join(paths) or "文件"),
                tool="diff",
                status=v.get("status"),
            )
        elif item in ("McpToolCall", "DynamicToolCall"):
            out.update(
                role="tool",
                text=compact(v.get("tool") or v.get("name") or "调用工具"),
                tool="mcp",
                status=v.get("status"),
            )
        elif item == "ContextCompaction":
            return dict(out, role="notice", text="上下文已压缩")
        elif item == "ImageView":
            return dict(
                out,
                role="notice",
                text="查看图片 · " + re.split(r"[/\\]", str(v.get("path")))[-1],
            )
        elif item == "Extension" and v.get("kind") == "web_search":
            return dict(out, role="notice", text="搜索 · " + compact(v.get("query")))
        else:
            return
    elif row.get("type") == "response_item" and kind in (
        "function_call_output",
        "custom_tool_call_output",
    ):
        out.update(role="image", text="")
    elif (
        row.get("type") == "response_item"
        and kind == "message"
        and v.get("role") in ("user", "assistant")
    ):
        text = plain(v.get("content"))
        if text.lstrip().startswith(
            (
                "<environment_context>",
                "<permissions instructions>",
                "# AGENTS.md",
                "<app-context>",
                "<turn_aborted>",
                "<system-reminder>",
            )
        ):
            return
        out.update(role="fallback", actual=v["role"], text=text, phase=v.get("phase"))
    elif (
        row.get("type") == "response_item"
        and kind == "image_generation_call"
        and v.get("result")
    ):
        out.update(role="image", text="")
    else:
        return
    if out["role"] == "tool":
        out["detail"] = ref(sid, off, "tool")
    out["images"] = [ref(sid, off, i) for i, _ in enumerate(media(v))]
    if out["text"] or out["images"]:
        return out


def file_history(sid, before=None, after=None):
    path = path_for(sid)
    stat = path.stat()
    end = min(int(before), stat.st_size) if before is not None else stat.st_size
    reset = after is not None and after > end
    with path.open("rb") as f:
        start = start_offset(f, end) if after is None or reset else max(0, int(after))
        f.seek(start)
        rows = []
        while f.tell() < end:
            off = f.tell()
            line = f.readline()
            if not line.endswith(b"\n"):
                f.seek(off)
                break
            try:
                projected = project(sid, off, json.loads(line))
                if projected:
                    rows.append(projected)
            except (ValueError, KeyError, TypeError, AttributeError):
                continue
        cursor = f.tell()
    # v2 stores both response items and display items. Use display messages once.
    native = {
        (r["role"], r["text"].strip())
        for r in rows
        if r["role"] in ("user", "assistant")
    }
    clean = []
    for r in rows:
        if r["role"] == "fallback":
            role = r.pop("actual")
            if (role, r["text"].strip()) in native:
                continue
            r["role"] = role
            r["fallback"] = True
        clean.append(r)
    return {
        "rows": clean,
        "before": start,
        "after": cursor,
        "reset": reset,
        "mtime": stat.st_mtime,
    }


def history_db():
    return sqlite3.connect(
        (HOME / "thread_history_1.sqlite").as_uri() + "?mode=ro", uri=True, timeout=2
    )


def picture_path(sid, v):
    source = (
        v.get("path")
        if v.get("type") == "imageView"
        else v.get("savedPath")
        if v.get("type") == "imageGeneration"
        else None
    )
    if not source:
        return
    cwd = Path(record(sid)["cwd"].removeprefix("\\\\?\\"))
    if not cwd.is_absolute() or cwd == cwd.parent or str(cwd).startswith("\\\\"):
        return
    path = Path(source.removeprefix("\\\\?\\") if os.name == "nt" else source)
    if str(path).startswith("\\\\"):
        return
    try:
        path = (cwd / path).resolve()
        if (
            path.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp", ".gif")
            and (
                cwd.resolve() in path.parents
                or HOME / "generated_images" / sid in path.parents
            )
            and path.is_file()
            and path.stat().st_size <= 32 * 1024 * 1024
        ):
            return path
    except OSError:
        return


def indexed_row(sid, ordinal, ms, v):
    off = -ordinal - 1
    k = v["type"]
    row = dict(key="i" + str(ordinal), time=ms, role="tool", text="", images=[])
    if k == "userMessage":
        text = plain(v.get("content"))
        if text.startswith("<send_user_message_question_reply>"):
            try:
                data = json.loads(
                    text.split(">", 1)[1].split(
                        "</send_user_message_question_reply>", 1
                    )[0]
                )
                text = "\n".join(str(item["answer"]) for item in data)
            except (KeyError, ValueError, TypeError):
                pass
        row.update(role="user", text=text)
    elif k in ("agentMessage", "plan"):
        row.update(
            role="assistant",
            text=v.get("text") or "",
            phase=v.get("phase"),
            questions=v.get("questions") or [],
            call=v.get("id"),
        )
    elif k == "commandExecution":
        row.update(text=compact(v.get("command"), 170) or "执行命令", tool="command")
    elif k == "fileChange":
        paths = [
            i["path"]
            for i in v.get("changes", [])
            if isinstance(i, dict) and "path" in i
        ]
        row.update(
            text="修改 " + compact(", ".join(paths)) if paths else "文件变更",
            tool="diff",
        )
    elif k in ("mcpToolCall", "dynamicToolCall"):
        row.update(
            text=compact(v.get("tool") or v.get("name") or "调用工具"), tool="mcp"
        )
    elif k == "webSearch":
        row.update(role="notice", text="搜索 · " + compact(v.get("query")))
    elif k == "contextCompaction":
        row.update(role="notice", text="上下文已压缩")
    elif k in ("imageGeneration", "imageView"):
        row.update(
            role="image",
            text="图片生成"
            if k == "imageGeneration"
            else "查看图片 · " + Path(v.get("path", "")).name,
        )
        if not v.get("result") and (
            (k == "imageView" and v.get("id")) or picture_path(sid, v)
        ):
            row["images"].append(ref(sid, off, "file"))
    elif k == "collabAgentToolCall":
        row.update(role="notice", text="子代理 · " + compact(v.get("tool")))
    elif k == "reasoning" and v.get("summary"):
        row.update(
            role="notice", text=compact(" ".join(str(x) for x in v["summary"]), 220)
        )
    else:
        return
    if row["role"] == "tool":
        row.update(detail=ref(sid, off, "tool"), status=v.get("status"))
    row["images"].extend(ref(sid, off, i) for i, _ in enumerate(media(v)))
    if row["text"] or row["images"] or row.get("questions"):
        return row


def indexed_history(db, sid, before, revision):
    mark = db.execute(
        "SELECT next_rollout_ordinal,items_revision FROM thread_history_projection_state WHERE thread_id=?",
        (sid,),
    ).fetchone()
    latest = db.execute(
        "SELECT rollout_ordinal,status,turn_id FROM thread_turns WHERE thread_id=? ORDER BY rollout_ordinal DESC LIMIT 1",
        (sid,),
    ).fetchone()
    if not latest:
        return
    version = encode([mark, latest])
    if before is None and revision == version:
        return {"same": True, "revision": version}
    end = int(before) if before is not None else 2**63 - 1
    turns = db.execute(
        """SELECT rollout_ordinal,status,turn_id,started_at,duration_ms,completed_at
        FROM thread_turns WHERE thread_id=? AND rollout_ordinal<? ORDER BY rollout_ordinal DESC LIMIT 7""",
        (sid, end),
    ).fetchall()
    start = turns[5][0] if len(turns) > 6 else 0
    rows = []
    status = {
        "inProgress": "task_started",
        "interrupted": "turn_aborted",
        "failed": "task_failed",
    }
    for ordinal, state, tid, ts, duration, done in turns[:6]:
        rows.append(
            (
                ordinal,
                dict(
                    key="t" + str(ordinal),
                    role="state",
                    time=(ts or 0) * 1000,
                    duration=duration,
                    turn=tid,
                    text=status.get(state, "task_complete"),
                    images=[],
                ),
            )
        )
    for ordinal, ms, raw in db.execute(
        """SELECT rollout_ordinal,created_at_ms,item_json FROM thread_items
        WHERE thread_id=? AND rollout_ordinal>=? AND rollout_ordinal<? AND item_type!='reasoning'
        ORDER BY rollout_ordinal""",
        (sid, start, end),
    ):
        r = indexed_row(sid, ordinal, ms, json.loads(raw))
        if r:
            rows.append((ordinal, r))
    return dict(
        rows=[r for _, r in sorted(rows, key=lambda pair: pair[0])],
        before=start,
        revision=version,
        running=latest[1] == "inProgress",
        lastTurn=latest[2],
    )


def history(sid, before=None, revision=None):
    record(sid)
    if (HOME / "thread_history_1.sqlite").is_file():
        try:
            with closing(history_db()) as db:
                db.execute("BEGIN")
                result = indexed_history(db, sid, before, revision)
                if result is not None:
                    return result
        except sqlite3.OperationalError as exc:
            if not str(exc).startswith(("no such column", "no such table")):
                raise
    path = path_for(sid)
    stamp = str(path.stat().st_size)
    if before is None and stamp == revision:
        return dict(same=True, revision=stamp)
    data = file_history(sid, before)
    last = next((r for r in reversed(data["rows"]) if r["role"] == "state"), {})
    return dict(
        data,
        revision=stamp,
        running=last.get("text") == "task_started",
        lastTurn=last.get("turn"),
    )
