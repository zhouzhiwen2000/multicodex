"""Local loopback host and transport for MultiCodex."""

import argparse
import base64
import json
import mimetypes
import os
import queue
import re
import shlex
import socket
import subprocess
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
PUBLIC = (ROOT / "dist").resolve()
CONFIG = (
    Path(os.environ.get("LOCALAPPDATA", Path.home() / ".config"))
    / "MultiCodex"
    / "hosts.json"
)
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
PORT = 17654
BOOT = "import sys,base64;exec(compile(base64.b64decode(sys.stdin.buffer.readline()),'multicodex','exec'))"


def bundle():
    src = "import sys,types\n"
    for name in ("history", "wire", "runtime"):
        code = (ROOT / (name + ".py")).read_text(encoding="utf8")
        src += f"m=types.ModuleType('{name}');sys.modules['{name}']=m;exec({code!r},m.__dict__)\n"
    src += (ROOT / "worker.py").read_text(encoding="utf8")
    return base64.b64encode(src.encode()) + b"\n"


def distros():
    if os.name != "nt":
        return []
    try:
        p = subprocess.run(
            ["wsl.exe", "--list", "--quiet"],
            timeout=7,
            capture_output=True,
            creationflags=NO_WINDOW,
        )
        if p.returncode:
            return []
        names = p.stdout.decode(
            "utf-16le" if b"\0" in p.stdout else "utf-8-sig"
        ).splitlines()
        return [
            n.strip() for n in names if n.strip() and not n.startswith("docker-desktop")
        ]
    except (OSError, UnicodeError, subprocess.TimeoutExpired):
        return []


def validate_remote(data):
    target = str(data.get("target", "")).strip()
    if len(target) > 200 or not re.fullmatch(
        r"(?:[a-zA-Z0-9_][\w.-]*@)?[a-zA-Z0-9_][a-zA-Z0-9_.-]*", target, re.ASCII
    ):
        raise ValueError("请填写 SSH 配置中的主机别名，或 user@host")
    port = int(data["port"]) if data.get("port") else None
    if port is not None and not 1 <= port <= 65535:
        raise ValueError("端口超出范围")
    return dict(
        kind="ssh",
        target=target,
        name=str(data.get("name", "")).strip()[:35] or target,
        port=port,
    )


def command(h):
    if h["kind"] in ("windows", "local"):
        if getattr(sys, "frozen", False):
            return [sys.executable, "--local-worker"]
        return [
            str(Path(sys.executable).with_name("python.exe"))
            if os.name == "nt"
            else sys.executable,
            "-I",
            "-u",
            "-B",
            "-c",
            BOOT,
            str(ROOT),
        ]
    # Fixed script only. No user input is interpolated into a remote shell.
    script = (
        'cd "$HOME" && export PATH="$HOME/.local/bin:$HOME/.npm-global/bin:$PATH" && exec python3 -I -u -B -c '
        + shlex.quote(BOOT)
    )
    if h["kind"] == "wsl":
        return ["wsl.exe", "--distribution", h["target"], "--exec", "sh", "-lc", script]
    validate_remote(h)
    args = [
        "ssh",
        "-T",
        "-o",
        "BatchMode=yes",
        "-o",
        "StrictHostKeyChecking=yes",
        "-o",
        "ClearAllForwardings=yes",
        "-o",
        "ForwardAgent=no",
        "-o",
        "ConnectTimeout=8",
        "-o",
        "ServerAliveInterval=25",
        "-o",
        "ServerAliveCountMax=3",
    ]
    if h.get("port"):
        args.extend(["-p", str(h["port"])])
    return args + [h["target"], "sh -lc " + shlex.quote(script)]


class Channel:
    def __init__(self, host):
        self.host = host
        self.lock = threading.Lock()
        self.proc = None
        self.pool = ThreadPoolExecutor(max_workers=1)

    def exchange(self, req):
        p = self.proc
        p.stdin.write((json.dumps(req, ensure_ascii=False) + "\n").encode())
        p.stdin.flush()
        line = p.stdout.readline()
        if not line:
            raise BrokenPipeError()
        return json.loads(line)

    def request(self, req):
        with self.lock:
            try:
                if self.proc is None or self.proc.poll() is not None:
                    self.proc = subprocess.Popen(
                        command(self.host),
                        stdin=subprocess.PIPE,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.DEVNULL,
                        creationflags=NO_WINDOW,
                        cwd=str(Path.home()),
                    )
                    if not (
                        getattr(sys, "frozen", False)
                        and self.host["kind"] in ("windows", "local")
                    ):
                        self.proc.stdin.write(bundle())
                result = self.pool.submit(self.exchange, req).result(
                    timeout=160
                    if req["op"] in ("goal", "goalWithPermissions")
                    else 115
                    if req["op"]
                    in ("send", "sendWithPermissions", "permissions", "attach", "steer")
                    else 60
                )
            except (OSError, TimeoutError, ValueError) as e:
                self.disconnect()
                message = {
                    "ssh": "SSH 连接不可用。请在本机确认主机指纹、密钥登录和远端 Python 3.9+。",
                    "wsl": "WSL 读取进程已断开，请检查发行版和 Python 3.9+。",
                    "windows": "本机读取进程已断开。",
                    "local": "本机读取进程已断开。",
                }[self.host["kind"]]
                raise ValueError(message + " 写入不会自动重试。") from e
            if not result["ok"]:
                raise ValueError(result["error"])
            return result["value"]

    def disconnect(self):
        p, self.proc = self.proc, None
        if p:
            try:
                p.stdin.close()
                p.wait(timeout=4)
            except (OSError, subprocess.TimeoutExpired):
                p.terminate()
            p.stdout.close()

    def close(self):
        with self.lock:
            self.disconnect()
            self.pool.shutdown(wait=False)


class Hosts:
    def __init__(self):
        self.lock = threading.RLock()
        self.writes = 0
        self.closing = False
        self.channels = {}
        self.hosts = {}
        names = distros()
        for name in names:
            key = "wsl:" + name
            self.hosts[key] = dict(
                id=key, kind="wsl", name="WSL" if len(names) == 1 else name, target=name
            )
        local = "windows" if os.name == "nt" else "local"
        self.hosts[local] = dict(
            id=local,
            kind=local,
            name="Windows"
            if os.name == "nt"
            else "macOS"
            if sys.platform == "darwin"
            else "Linux",
            target="localhost",
        )
        if CONFIG.is_file():
            for h in json.loads(CONFIG.read_text(encoding="utf8")):
                if h["id"].startswith("ssh:"):
                    self.hosts[h["id"]] = dict(validate_remote(h), id=h["id"])

    def save(self, hosts):
        CONFIG.parent.mkdir(parents=True, exist_ok=True)
        tmp = CONFIG.with_suffix(".tmp")
        tmp.write_text(
            json.dumps(
                [h for h in hosts.values() if h["kind"] == "ssh"], ensure_ascii=False
            ),
            encoding="utf8",
        )
        tmp.replace(CONFIG)
        self.hosts = hosts

    def prepare_close(self):
        with self.lock:
            if self.writes or any(
                c.request({"op": "activity"})
                for c in self.channels.values()
                if c.proc and c.proc.poll() is None
            ):
                raise ValueError(
                    "仍有任务或待回复的提问，可以直接关闭窗口，后台服务将继续运行"
                )
            self.closing = True

    def handle(self, data):
        write = data["op"] not in (
            "list",
            "history",
            "detail",
            "hosts",
            "models",
            "probe",
        )
        with self.lock:
            if self.closing:
                raise ValueError("MultiCodex 正在退出")
            if write:
                self.writes += 1
        try:
            return self.dispatch(data)
        finally:
            if write:
                with self.lock:
                    self.writes -= 1

    def dispatch(self, data):
        op = data["op"]
        key = data.get("host", "")
        if op == "hosts":
            return list(self.hosts.values())
        if op in ("sshAdd", "sshProbe"):
            new = validate_remote(data)
            probe = Channel(new)
            try:
                info = probe.request({"op": "probe"})
            finally:
                probe.close()
            if op == "sshProbe":
                return info
            key = "ssh:" + str(uuid.uuid4())
            new["id"] = key
            with self.lock:
                if any(
                    (h["target"], h.get("port")) == (new["target"], new["port"])
                    and h["kind"] == "ssh"
                    for h in self.hosts.values()
                ):
                    raise ValueError("这台主机已经添加")
                self.save({**self.hosts, key: new})
            return new
        with self.lock:
            if key not in self.hosts:
                raise ValueError("所选环境不存在")
            if op == "sshRemove":
                if self.hosts[key]["kind"] != "ssh":
                    raise ValueError("不能移除本地环境")
                channel = self.channels.get(key)
                if (
                    channel
                    and channel.proc
                    and channel.proc.poll() is None
                    and channel.request({"op": "activity"})
                ):
                    raise ValueError("仍有任务正在执行，暂时无法移除主机")
                self.save({k: v for k, v in self.hosts.items() if k != key})
                if key in self.channels:
                    self.channels.pop(key).close()
                return {}
            if key not in self.channels:
                self.channels[key] = Channel(self.hosts[key])
            ch = self.channels[key]
        return ch.request(data)

    def close(self):
        for ch in self.channels.values():
            ch.close()


class DesktopWindow:
    """A renewable GUI lease, independent of all Codex work."""

    def __init__(self):
        self.lock = threading.Lock()
        self.owner = None
        self.expires = 0
        self.events = queue.SimpleQueue()

    def request(self, req):
        action = req["action"]
        with self.lock:
            alive = self.owner and time.monotonic() < self.expires
            if action == "close":
                if alive:
                    self.events.put("close")
                return bool(alive)
            owner = req["owner"]
            if action == "open":
                if alive:
                    self.events.put("focus")
                    return False
                self.owner = owner
                self.events = queue.SimpleQueue()
                self.expires = time.monotonic() + 8
                return True
            if owner != self.owner:
                return "close"
            if action == "release":
                self.owner = None
                self.events.put("close")
                return True
            if action != "wait":
                raise ValueError("无效的窗口操作")
            self.expires = time.monotonic() + 8
            events = self.events
        try:
            return events.get(timeout=3)
        except queue.Empty:
            return None


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status, body, mime="application/json"):
        if isinstance(body, dict):
            body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' blob: data:; font-src 'self' data:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
        )
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except OSError:
            pass

    def local(self):
        return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"

    def do_GET(self):
        if not self.local():
            return self.reply(403, b"")
        name = urlsplit(self.path).path
        if not re.fullmatch(r"/[A-Za-z0-9_.\-/]*", name):
            return self.reply(404, b"")
        path = (PUBLIC / (name[1:] or "index.html")).resolve()
        if PUBLIC not in path.parents or not path.is_file():
            return self.reply(404, b"")
        mime = {
            ".js": "text/javascript",
            ".css": "text/css",
            ".svg": "image/svg+xml",
        }.get(path.suffix) or mimetypes.guess_type(path.name)[0]
        self.reply(200, path.read_bytes(), mime or "application/octet-stream")

    def do_POST(self):
        if not (
            self.local()
            and self.path == "/api"
            and self.headers.get("Origin") == "http://" + self.headers["Host"]
            and self.headers.get("Content-Type") == "application/json"
            and self.headers.get("X-MultiCodex") == "1"
        ):
            return self.reply(403, {"error": "来源不匹配"})
        try:
            length = int(self.headers.get("Content-Length", 0))
            if length < 1 or length > 36 * 1024 * 1024:
                raise ValueError("附件过大，请减小图片")
            req = json.loads(self.rfile.read(length))
            if not isinstance(req, dict):
                raise ValueError("请求格式无效")
            if req.get("op") == "window":
                value = self.server.window.request(req)
            elif req.get("op") == "shutdown":
                self.server.hosts.prepare_close()
                self.server.window.request({"action": "close"})
                threading.Thread(target=self.server.shutdown, daemon=True).start()
                value = {}
            else:
                value = self.server.hosts.handle(req)
            self.reply(200, {"result": value})
        except (TypeError, ValueError, KeyError, OSError) as exc:
            self.reply(400, {"error": str(exc)[:500]})


class Backend(ThreadingHTTPServer):
    allow_reuse_address = os.name != "nt"

    def server_bind(self):
        if os.name == "nt":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def __init__(self, port):
        super().__init__(("127.0.0.1", port), Handler)
        self.window = DesktopWindow()
        self.hosts = Hosts()

    def server_close(self):
        super().server_close()
        if hasattr(self, "hosts"):
            self.hosts.close()


def serve(port):
    with Backend(port) as api:
        try:
            api.serve_forever()
        except KeyboardInterrupt:
            pass


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--open", action="store_true")
    args = parser.parse_args()
    if args.open:
        from app import desktop

        return desktop(args.port)
    serve(args.port)


if __name__ == "__main__":
    main()
