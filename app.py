"""Desktop entry point. Only the loopback UI runs in a system webview."""

import argparse
import http.client
import json
import os
import sys
import tempfile
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path

import server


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


def activate(port):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=6)
    try:
        connection.request(
            "POST",
            "/api",
            b'{"op":"focus"}',
            {
                "Origin": f"http://127.0.0.1:{port}",
                "X-MultiCodex": "1",
                "Content-Type": "application/json",
            },
        )
        resp = connection.getresponse()
        if (
            resp.status != 200
            or json.loads(resp.read(256)).get("result") != "MultiCodex"
        ):
            raise OSError(f"本机端口 {port} 已被占用，请先退出旧版服务。")
    finally:
        connection.close()


def smoke_check(window, passed):
    # Run exclusively with the disposable profile created by --smoke-test.
    try:
        for _ in range(80):
            if (
                str(
                    window.run_js(
                        "document.querySelector('textarea[aria-label=消息]') ? 1 : 0"
                    )
                )
                == "1"
            ):
                break
            time.sleep(0.15)
        window.run_js("""(()=>{
          const el=document.querySelector('textarea[aria-label=消息]')
          el.focus()
          Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set.call(el,'/')
          el.dispatchEvent(new Event('input',{bubbles:true}))
        })()""")
        for _ in range(20):
            if (
                str(
                    window.run_js(
                        "document.querySelectorAll('#cmd-plan,#cmd-goal').length"
                    )
                )
                == "2"
            ):
                passed.set()
                break
            time.sleep(0.15)
    finally:
        window.destroy()


def desktop(port=server.PORT, smoke=False):
    import webview

    environment()
    profile = server.CONFIG.parent / "webview"
    profile.mkdir(parents=True, exist_ok=True)
    try:
        api = ThreadingHTTPServer(("127.0.0.1", port), server.Handler)
    except OSError:
        activate(port)
        return
    api.hosts = server.Hosts()
    webview.settings["ALLOW_FILE_URLS"] = False
    window = webview.create_window(
        "MultiCodex",
        f"http://127.0.0.1:{api.server_port}/?desktop",
        width=1230,
        height=820,
        min_size=(420, 450),
        text_select=True,
        zoomable=True,
    )
    checking = threading.Lock()

    def verify_close():
        try:
            api.hosts.prepare_close()
        except ValueError:
            window.run_js("window.dispatchEvent(new Event('close-blocked'))")
        else:
            window.destroy()
        finally:
            checking.release()

    def closing():
        # Never wait on an SSH process on the GUI thread.
        if api.hosts.closing:
            return True
        if checking.acquire(blocking=False):
            threading.Thread(target=verify_close, daemon=True).start()
        return False

    def focus():
        window.restore()
        window.show()

    api.focus = focus
    api.exit_app = window.destroy
    window.events.closing += closing
    passed = threading.Event()
    if smoke:
        window.events.loaded += lambda: smoke_check(window, passed)
    service = threading.Thread(target=api.serve_forever, daemon=True)
    service.start()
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
        api.shutdown()
        service.join()
        api.server_close()
        api.hosts.close()
    if smoke and not passed.is_set():
        raise SystemExit(2)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--local-worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--smoke-test", action="store_true")
    args = parser.parse_args()
    if args.local_worker:
        import worker

        worker.run()
    elif args.smoke_test:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as root:
            os.environ["CODEX_HOME"] = root
            server.CONFIG = Path(root) / "hosts.json"
            server.distros = lambda: []
            desktop(0, True)
    else:
        desktop()


if __name__ == "__main__":
    main()
