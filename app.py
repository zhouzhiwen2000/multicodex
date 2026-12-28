"""Desktop entry point. Only the loopback UI runs in a system webview."""

import argparse
import http.client
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from contextlib import suppress
from pathlib import Path

import server


def local_path(target, host, cwd):
    """Resolve only local paths or paths on a known WSL distribution."""
    if not target or any(ord(c) < 32 for c in target):
        raise ValueError("无效的文件路径")
    if host.startswith("ssh:"):
        raise ValueError("SSH 文件位于远程主机")
    if os.name == "nt":
        target = target.replace("\\", "/")
        cwd = cwd.removeprefix("\\\\?\\").replace("\\", "/")
        if not re.match(r"^(?:[a-zA-Z]:)?/", target):
            target = cwd.rstrip("/") + "/" + target
        if target.startswith("//") or '"' in target:
            raise ValueError("不支持网络共享路径")
        if re.match(r"^/[A-Za-z]:/", target):
            target = target[1:]
        if target.startswith("/") and host.startswith("wsl:"):
            distro = host[4:]
            if distro not in server.distros():
                raise ValueError("WSL 发行版不可用")
            drive = re.match(r"^/mnt/([a-zA-Z])(?:/|$)", target)
            if drive:
                target = drive[1] + ":/" + target[drive.end():]
            else:
                target = "//wsl.localhost/" + distro + target
        if ":" in target[2:] or not (
            re.match(r"^[A-Za-z]:/", target) or target.startswith("//wsl.localhost/")
        ):
            raise ValueError("请使用完整的本机路径")
    path = Path(cwd) / target
    if not path.is_absolute():
        raise ValueError("无法确定文件所在目录")
    return Path(os.path.normpath(path))


def reveal_path(target, host, cwd):
    try:
        path = local_path(target, host, cwd)
        folder = path.is_dir()
        if not folder and not path.is_file():
            return "文件或目录不存在，可能已移动"
        if os.name == "nt":
            if folder:
                os.startfile(path, "explore")
            else:
                exe = Path(os.environ["WINDIR"]) / "explorer.exe"
                subprocess.Popen(f'"{exe}" /select,"{path}"', executable=str(exe))
        elif sys.platform == "darwin":
            subprocess.Popen(["open", *([] if folder else ["-R"]), str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path if folder else path.parent)])
        return ""
    except ValueError as err:
        return str(err)
    except OSError:
        return "无法在文件管理器中打开此路径"


def environment():
    if os.name == "nt":
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "MultiCodex.Desktop"
        )
    else:
        # GUI launchers do not necessarily inherit an interactive shell PATH.
        paths = os.environ.get("PATH", os.defpath).split(os.pathsep)
        home = Path.home()
        for directory in (
            "/opt/homebrew/bin",
            "/usr/local/bin",
            home / ".local/bin",
            home / ".npm-global/bin",
            home / ".volta/bin",
        ):
            if str(directory) not in paths:
                paths.append(str(directory))
        os.environ["PATH"] = os.pathsep.join(paths)


class Client:
    def __init__(self, port):
        self.port = port
        self.owner = uuid.uuid4().hex

    def request(self, action):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            connection.request(
                "POST",
                "/api",
                json.dumps(dict(op="window", action=action, owner=self.owner)),
                {
                    "Origin": f"http://127.0.0.1:{self.port}",
                    "X-MultiCodex": "1",
                    "Content-Type": "application/json",
                },
            )
            resp = connection.getresponse()
            if resp.status != 200:
                raise OSError(f"端口 {self.port} 未运行兼容的 MultiCodex 后台服务")
            return json.loads(resp.read(512))["result"]
        finally:
            connection.close()

    def open(self):
        try:
            return self.request("open")
        except ConnectionRefusedError:
            pass
        # The service outlives the window. It has no inherited console or pipes.
        command = [sys.executable]
        if not getattr(sys, "frozen", False):
            command += ["-B", str(Path(__file__).resolve())]
        service = subprocess.Popen(
            [*command, "--service", "--port", str(self.port)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=server.NO_WINDOW,
            start_new_session=os.name != "nt",
            cwd=str(Path.home()),
            env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"},
        )
        for _ in range(70):
            time.sleep(0.1)
            try:
                return self.request("open")
            except ConnectionRefusedError:
                if service.poll() is not None:
                    break
        raise OSError("无法启动 MultiCodex 后台服务")

    def listen(self, window, closed):
        while not closed.is_set():
            try:
                event = self.request("wait")
                if closed.is_set():
                    return
                if event == "focus":
                    if os.name != "nt" or str(window.native.WindowState) == "Minimized":
                        window.restore()
                    window.show()
                elif event == "close":
                    window.destroy()
                    return
            except (OSError, http.client.HTTPException):
                closed.wait(1)


def check_windows_caption(window):
    def wait_for(script, expected):
        for _ in range(60):
            if window.run_js(script) in (expected, str(expected)):
                return
            time.sleep(0.05)
        raise AssertionError(f"Unexpected desktop state: {script}")

    wait_for("document.querySelectorAll('.window-controls button').length", 3)
    original = window.width, window.height
    for _ in range(2):
        for maximized in (1, 0):
            window.run_js(
                "document.querySelector('.window-controls button:nth-child(2)').click()"
            )
            wait_for(
                "document.querySelectorAll('.window-controls[data-maximized=true]').length",
                maximized,
            )
        time.sleep(0.2)
        restored = window.width, window.height
        if original != restored:
            raise AssertionError(
                f"Window size changed on restore: {original} to {restored}"
            )


def smoke_check(window, passed):
    # Run exclusively with the disposable profile created by --smoke-test.
    try:
        if os.name == "nt":
            check_windows_caption(window)
        # GTK passes a character count to a byte-counted JavaScript API.
        field = "textarea[aria-label]"
        for _ in range(80):
            if window.run_js(f"document.querySelector('{field}') ? 1 : 0") in (1, "1"):
                break
            time.sleep(0.15)
        else:
            return
        window.run_js("""(()=>{
          const el=document.querySelector('textarea[aria-label]')
          el.focus()
          Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set.call(el,'/')
          el.dispatchEvent(new Event('input',{bubbles:true}))
        })()""")
        for _ in range(20):
            if window.run_js(
                "document.querySelectorAll('#cmd-plan,#cmd-goal').length"
            ) in (2, "2"):
                passed.set()
                break
            time.sleep(0.15)
    finally:
        if os.name == "nt" and passed.is_set():
            window.run_js("document.querySelector('.window-close').click()")
            if window.events.closed.wait(5):
                return
            passed.clear()
        window.destroy()


def desktop(port=server.PORT, smoke=False):
    import webview

    environment()
    profile = server.CONFIG.parent / "webview"
    profile.mkdir(parents=True, exist_ok=True)
    client = Client(port)
    if not client.open():
        return
    webview.settings["ALLOW_FILE_URLS"] = False
    window = webview.create_window(
        "MultiCodex",
        f"http://127.0.0.1:{port}/?desktop",
        width=1230,
        height=820,
        min_size=(420, 450),
        text_select=True,
        zoomable=True,
    )
    window.expose(reveal_path)
    if os.name == "nt":
        import windows_frame

        windows_frame.install(window)
    closed = threading.Event()
    threading.Thread(target=client.listen, args=(window, closed), daemon=True).start()
    passed = threading.Event()
    if smoke:
        window.events.loaded += lambda: smoke_check(window, passed)
    try:
        gui = (
            "edgechromium"
            if os.name == "nt"
            else "cocoa"
            if sys.platform == "darwin"
            else "gtk"
        )
        webview.start(
            gui=gui,
            private_mode=smoke,
            storage_path=str(profile),
            icon=str(server.ROOT / "desktop/icon.png") if gui == "gtk" else None,
        )
    finally:
        closed.set()
        with suppress(OSError, http.client.HTTPException):
            client.request("release")
    if smoke and not passed.is_set():
        raise SystemExit(2)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--local-worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--smoke-test", action="store_true")
    parser.add_argument("--service", action="store_true")
    parser.add_argument("--port", type=int, default=server.PORT)
    args = parser.parse_args()
    if args.local_worker:
        import worker

        worker.run()
    elif args.service:
        environment()
        server.serve(args.port)
    elif args.smoke_test:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as root:
            os.environ["CODEX_HOME"] = root
            server.CONFIG = Path(root) / "hosts.json"
            server.distros = lambda: []
            with server.Backend(0) as backend:
                threading.Thread(target=backend.serve_forever, daemon=True).start()
                try:
                    desktop(backend.server_port, True)
                finally:
                    backend.shutdown()
    else:
        desktop(args.port)


if __name__ == "__main__":
    main()
