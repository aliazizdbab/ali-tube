from __future__ import annotations

import asyncio
import time
from typing import Awaitable, Callable, Optional


def format_size(num_bytes: float) -> str:
    if num_bytes <= 0:
        return "0 B"
    units = ("B", "KB", "MB", "GB", "TB")
    size = float(num_bytes)
    for unit in units:
        if size < 1024.0 or unit == units[-1]:
            return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} B"
        size /= 1024.0
    return f"{size:.1f} TB"


def format_duration(seconds: Optional[float]) -> str:
    if not seconds or seconds <= 0:
        return ""
    total = int(seconds)
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if h > 0:
        return f"{h:d}:{m:02d}:{s:02d}"
    return f"{m:d}:{s:02d}"


def build_progress_bar(done: int, total: int, width: int = 12) -> str:
    if total <= 0:
        return f"`[{'░' * width}]` {format_size(done)}"
    ratio = max(0.0, min(1.0, done / total))
    filled = int(round(ratio * width))
    bar = "█" * filled + "░" * (width - filled)
    pct = int(ratio * 100)
    return f"`[{bar}]` **{pct}%** ({format_size(done)} / {format_size(total)})"


class ThrottledProgressUpdater:
    """Safely throttles status message edits so Telegram rate limits are respected."""

    def __init__(
        self,
        edit_fn: Callable[[str], Awaitable[None]],
        min_interval: float = 2.5,
    ) -> None:
        self._edit_fn = edit_fn
        self._min_interval = min_interval
        self._last_update = 0.0
        self._last_text = ""
        self._lock = asyncio.Lock()

    async def update(self, text: str, force: bool = False) -> None:
        now = time.monotonic()
        if not force and (now - self._last_update) < self._min_interval:
            return
        if text == self._last_text:
            return
        async with self._lock:
            now = time.monotonic()
            if not force and (now - self._last_update) < self._min_interval:
                return
            if text == self._last_text:
                return
            self._last_update = now
            self._last_text = text
            try:
                await self._edit_fn(text)
            except Exception:
                # Ignore Telegram MessageNotModifiedError or transient edit errors
                pass
