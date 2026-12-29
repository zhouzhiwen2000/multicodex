"""Build from the checkout, with the frontend already in dist/."""

import os
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
os.chdir(root)
if not Path("dist/index.html").is_file():
    raise SystemExit("Run npm run build first")
if sys.platform not in ("darwin", "win32"):
    raise SystemExit("Use desktop/build-linux.sh on Linux")

args = [
    sys.executable,
    "-m",
    "PyInstaller",
    "--noconfirm",
    "--windowed",
    "--onedir",
    "--name",
    "MultiCodex",
    "--icon",
    str(root / "desktop/icon.png"),
    "--noupx",
    "--distpath",
    ".build/packages",
    "--specpath",
    str(root / ".build"),
    "--workpath",
    ".build/work",
    "--log-level",
    "WARN",
]
for path in (
    "dist",
    "LICENSE",
    "worker.py",
    "runtime.py",
    "wire.py",
    "history.py",
    "desktop/icon.png",
):
    destination = "dist" if path == "dist" else str(Path(path).parent)
    args.extend(["--add-data", str(root / path) + ":" + destination])
if sys.platform == "win32":
    # Keep the stdio MCP distribution private, outside the served dist/ tree.
    for package in ("@playwright/mcp", "playwright", "playwright-core"):
        folder = Path("node_modules") / package
        args.extend(["--add-data", str(root / folder) + ":" + str(folder)])
if sys.platform == "darwin":
    args.extend(["--osx-bundle-identifier", "com.zhouzhiwen2000.multicodex"])
subprocess.run([*args, str(root / "app.py")], check=True)
