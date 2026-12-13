from __future__ import annotations

import asyncio
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from typing import AsyncIterator, Deque, Dict, Optional, Set, Tuple


class RateLimiter:
    """Per-user sliding-window rate limiter, active-job guard, and global concurrency semaphore."""

    def __init__(
        self,
        max_concurrent: int = 3,
        max_requests: int = 5,
        window_seconds: int = 60,
    ) -> None:
        self.max_concurrent = max_concurrent
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._semaphore = asyncio.Semaphore(max_concurrent)
        self._user_hits: Dict[int, Deque[float]] = defaultdict(deque)
        self._active_users: Set[int] = set()
        self._active_jobs: int = 0

    @property
    def active_jobs(self) -> int:
        return self._active_jobs

    def is_user_busy(self, user_id: int) -> bool:
        return user_id in self._active_users

    def check_rate_limit(self, user_id: int, bypass: bool = False) -> Tuple[bool, int]:
        """Return (allowed, retry_after_seconds)."""
        if bypass:
            return True, 0

        now = time.monotonic()
        hits = self._user_hits[user_id]
        cutoff = now - self.window_seconds
        while hits and hits[0] <= cutoff:
            hits.popleft()

        if len(hits) >= self.max_requests:
            retry_after = max(1, int(hits[0] + self.window_seconds - now) + 1)
            return False, retry_after

        hits.append(now)
        return True, 0

    def would_queue(self) -> bool:
        return self._semaphore.locked()

    @asynccontextmanager
    async def acquire_job(self, user_id: int) -> AsyncIterator[None]:
        self._active_users.add(user_id)
        try:
            async with self._semaphore:
                self._active_jobs += 1
                try:
                    yield
                finally:
                    self._active_jobs -= 1
        finally:
            self._active_users.discard(user_id)
