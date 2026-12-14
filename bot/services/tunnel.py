from __future__ import annotations

import asyncio
import logging
import os
import re
import shutil
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

TRYCLOUDFLARE_RE = re.compile(r"https://[a-zA-Z0-9-]+\.trycloudflare\.com")


@dataclass
class TunnelStatus:
    running: bool
    url: str = ""
    mode: str = "quick"  # "quick" or "named"
    started_at: float = 0.0
    error: str = ""
    binary_found: bool = False


class CloudflareTunnelManager:
    """Manages an embedded cloudflared process exposing the local Admin API over HTTPS."""

    def __init__(self, local_port: int, tunnel_token: str = "") -> None:
        self.local_port = local_port
        self.tunnel_token = tunnel_token.strip()
        self._proc: Optional[asyncio.subprocess.Process] = None
        self._reader_task: Optional[asyncio.Task] = None
        self._url: str = ""
        self._started_at: float = 0.0
        self._error: str = ""
        self._lock = asyncio.Lock()

    @staticmethod
    def find_binary() -> Optional[str]:
        found = shutil.which("cloudflared")
        if found:
            return found
        candidates = [
            Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
            / "cloudflared"
            / "cloudflared.exe",
            Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))
            / "cloudflared"
            / "cloudflared.exe",
            Path(os.environ.get("LOCALAPPDATA", ""))
            / "Microsoft"
            / "WinGet"
            / "Links"
            / "cloudflared.exe",
            Path("/usr/local/bin/cloudflared"),
            Path("/usr/bin/cloudflared"),
        ]
        for c in candidates:
            if c.is_file():
                return str(c)
        return None

    def get_status(self) -> TunnelStatus:
        binary = self.find_binary()
        running = self._proc is not None and self._proc.returncode is None
        return TunnelStatus(
            running=running,
            url=self._url if running else "",
            mode="named" if self.tunnel_token else "quick",
            started_at=self._started_at if running else 0.0,
            error=self._error,
            binary_found=binary is not None,
        )

    async def start(self, token_override: str = "") -> TunnelStatus:
        async with self._lock:
            if self._proc is not None and self._proc.returncode is None:
                return self.get_status()

            binary = self.find_binary()
            if not binary:
                self._error = (
                    "cloudflared binary not found. Install via: winget install Cloudflare.cloudflared"
                )
                return self.get_status()

            token = token_override.strip() or self.tunnel_token
            self._url = ""
            self._error = ""

            if token:
                cmd = [binary, "tunnel", "--no-autoupdate", "run", "--token", token]
            else:
                cmd = [
                    binary,
                    "tunnel",
                    "--no-autoupdate",
                    "--url",
                    f"http://127.0.0.1:{self.local_port}",
                ]

            creationflags = 0
            if os.name == "nt":
                creationflags = getattr(
                    asyncio.subprocess, "CREATE_NO_WINDOW", 0x08000000
                )

            try:
                self._proc = await asyncio.create_subprocess_exec(
                    *cmd,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                    creationflags=creationflags,
                )
                self._started_at = time.time()
            except Exception as exc:
                self._error = str(exc)
                self._proc = None
                return self.get_status()

            url_ready = asyncio.Event()

            async def _read_stream(stream: Optional[asyncio.StreamReader]) -> None:
                if stream is None:
                    return
                try:
                    while True:
                        line_bytes = await stream.readline()
                        if not line_bytes:
                            break
                        line = line_bytes.decode("utf-8", errors="ignore").strip()
                        if not line:
                            continue
                        match = TRYCLOUDFLARE_RE.search(line)
                        if match:
                            self._url = match.group(0)
                            url_ready.set()
                            logger.info("Cloudflare Tunnel ready: %s", self._url)
                        elif "Registered tunnel connection" in line and token:
                            self._url = "Connected (Custom Cloudflare Tunnel)"
                            url_ready.set()
                        elif "ERR" in line and not self._url:
                            self._error = line[:200]
                except asyncio.CancelledError:
                    pass
                except Exception as exc:
                    logger.debug("cloudflared reader stopped: %s", exc)

            async def _pump_streams() -> None:
                await asyncio.gather(
                    _read_stream(self._proc.stdout),
                    _read_stream(self._proc.stderr),
                    return_exceptions=True,
                )

            self._reader_task = asyncio.create_task(_pump_streams())

            # Wait up to 15 seconds for the tunnel URL to appear
            try:
                await asyncio.wait_for(url_ready.wait(), timeout=15.0)
            except asyncio.TimeoutError:
                if self._proc.returncode is not None:
                    self._error = self._error or f"cloudflared exited with code {self._proc.returncode}"
                elif token:
                    self._url = "Connected (Custom Cloudflare Tunnel)"
                else:
                    self._error = "Timed out waiting for Cloudflare Tunnel URL."

            return self.get_status()

    async def stop(self) -> TunnelStatus:
        async with self._lock:
            if self._proc is not None and self._proc.returncode is None:
                try:
                    self._proc.terminate()
                    await asyncio.wait_for(self._proc.wait(), timeout=5.0)
                except Exception:
                    try:
                        self._proc.kill()
                    except Exception:
                        pass
            if self._reader_task is not None and not self._reader_task.done():
                self._reader_task.cancel()
            self._proc = None
            self._reader_task = None
            self._url = ""
            self._started_at = 0.0
            self._error = ""
            return self.get_status()
