import asyncio
import pytest

from bot.rate_limiter import RateLimiter


def test_rate_limit_window_and_bypass():
    rl = RateLimiter(max_concurrent=2, max_requests=2, window_seconds=60)

    assert rl.check_rate_limit(1) == (True, 0)
    assert rl.check_rate_limit(1) == (True, 0)
    allowed, retry = rl.check_rate_limit(1)
    assert not allowed
    assert retry >= 1

    # Admin bypass ignores limit
    assert rl.check_rate_limit(1, bypass=True) == (True, 0)


@pytest.mark.asyncio
async def test_concurrency_and_busy_user():
    rl = RateLimiter(max_concurrent=1, max_requests=5, window_seconds=60)
    assert not rl.is_user_busy(10)

    async with rl.acquire_job(10):
        assert rl.is_user_busy(10)
        assert rl.active_jobs == 1
        assert rl.would_queue()
        await asyncio.sleep(0.01)

    assert not rl.is_user_busy(10)
    assert rl.active_jobs == 0
    assert not rl.would_queue()
