from __future__ import annotations

import asyncio
import time
import uuid
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import AsyncIterator, Deque, Dict, List, Optional, Set, Tuple


class JobCancelledError(Exception):
    """Raised when an administrator cancels an active download job."""


@dataclass
class ActiveJob:
    job_id: str
    user_id: int
    user_name: str
    platform: str
    url: str
    title: str = ""
    stage: str = "queued"  # queued, downloading, uploading
    progress_pct: int = 0
    started_at: float = field(default_factory=time.time)
    cancelled: bool = False
    _task: Optional[asyncio.Task] = field(default=None, repr=False)

    def to_dict(self) -> dict[str, object]:
        return {
            "job_id": self.job_id,
            "user_id": self.user_id,
            "user_name": self.user_name,
            "platform": self.platform,
            "url": self.url,
            "title": self.title,
            "stage": self.stage,
            "progress_pct": self.progress_pct,
            "started_at": self.started_at,
            "cancelled": self.cancelled,
        }


class RateLimiter:
    """Per-user sliding-window rate limiter, active-job registry, cancel support & dynamic concurrency."""

    def __init__(
        self,
        max_concurrent: int = 3,
        max_requests: int = 5,
        window_seconds: int = 60,
    ) -> None:
        self.max_concurrent = max(1, max_concurrent)
        self.max_requests = max(1, max_requests)
        self.window_seconds = max(5, window_seconds)
        self._cond = asyncio.Condition()
        self._user_hits: Dict[int, Deque[float]] = defaultdict(deque)
        self._active_users: Set[int] = set()
        self._running_count: int = 0
        self._jobs: Dict[str, ActiveJob] = {}

    def update_limits(
        self,
        max_concurrent: Optional[int] = None,
        max_requests: Optional[int] = None,
        window_seconds: Optional[int] = None,
    ) -> None:
        if max_concurrent is not None:
            self.max_concurrent = max(1, min(20, int(max_concurrent)))
        if max_requests is not None:
            self.max_requests = max(1, min(200, int(max_requests)))
        if window_seconds is not None:
            self.window_seconds = max(5, min(3600, int(window_seconds)))

    @property
    def active_jobs(self) -> int:
        return self._running_count

    def list_jobs(self) -> List[ActiveJob]:
        return sorted(self._jobs.values(), key=lambda j: j.started_at)

    def get_job(self, job_id: str) -> Optional[ActiveJob]:
        return self._jobs.get(job_id)

    def cancel_job(self, job_id: str) -> bool:
        job = self._jobs.get(job_id)
        if not job:
            return False
        job.cancelled = True
        if job._task is not None and not job._task.done():
            job._task.cancel()
        return True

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
        return self._running_count >= self.max_concurrent

    @asynccontextmanager
    async def acquire_job(
        self,
        user_id: int,
        user_name: str = "",
        platform: str = "",
        url: str = "",
        title: str = "",
    ) -> AsyncIterator[ActiveJob]:
        job = ActiveJob(
            job_id=uuid.uuid4().hex[:8],
            user_id=user_id,
            user_name=user_name or str(user_id),
            platform=platform,
            url=url,
            title=title,
            stage="queued" if self.would_queue() else "downloading",
            _task=asyncio.current_task(),
        )
        self._active_users.add(user_id)
        self._jobs[job.job_id] = job
        acquired = False
        try:
            async with self._cond:
                while self._running_count >= self.max_concurrent:
                    if job.cancelled:
                        raise JobCancelledError("Cancelled while queued")
                    await self._cond.wait()
                if job.cancelled:
                    raise JobCancelledError("Cancelled before start")
                self._running_count += 1
                acquired = True
            job.stage = "downloading"
            yield job
        finally:
            if acquired:
                async with self._cond:
                    self._running_count = max(0, self._running_count - 1)
                    self._cond.notify_all()
            self._jobs.pop(job.job_id, None)
            self._active_users.discard(user_id)
