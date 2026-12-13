"""Standalone Windows Desktop Control App for Ali Tube (native WebView2 window)."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import quote

import httpx
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent


def _is_api_ready(port: int, api_key: str) -> bool:
    try:
        r = httpx.get(
            f"http://127.0.0.1:{port}/api/ping",
            headers={"X-API-Key": api_key},
            timeout=1.5,
        )
        return r.status_code == 200
    except Exception:
        return False


def _ensure_bot_running(port: int, api_key: str) -> None:
    if _is_api_ready(port, api_key):
        return

    python_exe = sys.executable
    creationflags = 0
    if os.name == "nt":
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(
            subprocess, "DETACHED_PROCESS", 0
        )

    subprocess.Popen(
        [python_exe, str(BASE_DIR / "run.py")],
        cwd=str(BASE_DIR),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=creationflags,
    )

    deadline = time.monotonic() + 12.0
    while time.monotonic() < deadline:
        if _is_api_ready(port, api_key):
            return
        time.sleep(0.4)


def main() -> None:
    load_dotenv(BASE_DIR / ".env", override=True)
    port = int(os.getenv("ADMIN_API_PORT", "8080"))
    api_key = os.getenv("ADMIN_API_KEY", "").strip()

    _ensure_bot_running(port, api_key)

    url = f"http://127.0.0.1:{port}/"
    if api_key:
        url = f"{url}?key={quote(api_key)}"

    try:
        import webview

        webview.create_window(
            title="Ali Tube Control",
            url=url,
            width=1180,
            height=780,
            min_size=(460, 620),
            background_color="#121318",
        )
        webview.start(gui="edgechromium" if os.name == "nt" else None)
        return
    except Exception as exc:
        print(f"Native WebView fallback ({exc}), launching Edge app window...")

    edge = (
        shutil.which("msedge")
        or r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
    )
    if Path(edge).exists():
        subprocess.Popen([edge, f"--app={url}"])
    else:
        import webbrowser

        webbrowser.open(url)


if __name__ == "__main__":
    main()
