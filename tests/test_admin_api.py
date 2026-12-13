import httpx
import pytest

from bot.admin_api import BotRuntimeBridge, create_admin_app
from bot.config import Settings
from bot.database import Database
from bot.rate_limiter import RateLimiter


@pytest.mark.asyncio
async def test_admin_api_endpoints(tmp_path):
    settings = Settings(
        bot_token="123:test",
        admin_ids={6230253335},
        admin_api_key="secret-test-key",
        db_path=tmp_path / "api.db",
        web_panel_dir=tmp_path / "no_web",
    )
    db = Database(settings.db_path)
    await db.init()
    await db.upsert_user(101, "ahmed", "Ahmed")
    await db.log_download(
        user_id=101,
        platform="youtube",
        title="Sample Short",
        url="https://youtube.com/shorts/abc",
        media_type="video",
        quality="720p",
        file_size_bytes=10 * 1024 * 1024,
        status="success",
    )

    sent_messages = []

    async def fake_broadcast(text: str):
        sent_messages.append(text)
        return 1, 0

    bridge = BotRuntimeBridge(
        settings=settings,
        db=db,
        rate_limiter=RateLimiter(),
        bot_username="Alitubemate_bot",
        broadcast_fn=fake_broadcast,
    )
    app = create_admin_app(bridge)

    headers = {"X-API-Key": "secret-test-key"}
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        # Unauthorized check
        r = await client.get("/api/stats")
        assert r.status_code == 401

        # Ping
        r = await client.get("/api/ping", headers=headers)
        assert r.status_code == 200
        assert r.json()["bot_username"] == "Alitubemate_bot"

        # Stats
        r = await client.get("/api/stats", headers=headers)
        assert r.status_code == 200
        data = r.json()
        assert data["total_users"] == 1
        assert data["total_downloads"] == 1
        assert data["paused"] is False

        # Pause & resume
        r = await client.post("/api/bot/pause", headers=headers)
        assert r.status_code == 200 and r.json()["paused"] is True
        assert await db.is_bot_paused() is True

        r = await client.post("/api/bot/resume", headers=headers)
        assert r.status_code == 200 and r.json()["paused"] is False

        # Users & per-user quota
        r = await client.get("/api/users?search=Ahmed", headers=headers)
        assert r.status_code == 200
        assert r.json()["total"] == 1

        r = await client.put(
            "/api/users/101/quota",
            headers=headers,
            json={"video_limit": 5, "mb_limit": 150},
        )
        assert r.status_code == 200
        assert r.json()["quota"]["video_limit"] == 5
        assert r.json()["quota"]["is_custom"] is True

        # Default quota
        r = await client.put(
            "/api/settings/quota",
            headers=headers,
            json={"video_limit": 12, "mb_limit": 300},
        )
        assert r.status_code == 200
        assert await db.get_default_quotas() == (12, 300)

        # History
        r = await client.get("/api/history?user_id=101", headers=headers)
        assert r.status_code == 200
        hist = r.json()
        assert hist["total"] == 1
        assert hist["items"][0]["title"] == "Sample Short"
        assert hist["items"][0]["url"] == "https://youtube.com/shorts/abc"

        # Broadcast
        r = await client.post(
            "/api/broadcast",
            headers=headers,
            json={"text": "Hello users"},
        )
        assert r.status_code == 200
        assert r.json()["sent"] == 1
        assert sent_messages == ["Hello users"]

    await db.close()
