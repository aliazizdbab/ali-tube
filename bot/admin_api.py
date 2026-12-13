from __future__ import annotations

import hmac
import logging
from dataclasses import dataclass
from typing import Awaitable, Callable, Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from bot.config import Settings
from bot.database import Database
from bot.rate_limiter import RateLimiter

logger = logging.getLogger(__name__)


@dataclass
class BotRuntimeBridge:
    settings: Settings
    db: Database
    rate_limiter: RateLimiter
    bot_username: str = ""
    broadcast_fn: Optional[Callable[[str], Awaitable[tuple[int, int]]]] = None


class QuotaUpdatePayload(BaseModel):
    video_limit: Optional[int] = Field(default=None, ge=0)
    mb_limit: Optional[int] = Field(default=None, ge=0)
    reset: bool = False


class DefaultQuotaPayload(BaseModel):
    video_limit: int = Field(ge=0)
    mb_limit: int = Field(ge=0)


class BroadcastPayload(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


def create_admin_app(bridge: BotRuntimeBridge) -> FastAPI:
    app = FastAPI(title=f"{bridge.settings.bot_name} Control API", version="1.0.0")

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    async def verify_api_key(
        x_api_key: Optional[str] = Header(default=None, alias="X-API-Key"),
    ) -> None:
        expected = bridge.settings.admin_api_key
        if not expected:
            raise HTTPException(
                status_code=503,
                detail="ADMIN_API_KEY is not configured on the bot server.",
            )
        if not x_api_key or not hmac.compare_digest(x_api_key, expected):
            raise HTTPException(status_code=401, detail="Invalid API key.")

    @app.get("/api/ping", dependencies=[Depends(verify_api_key)])
    async def ping():
        return {
            "ok": True,
            "bot_name": bridge.settings.bot_name,
            "bot_username": bridge.bot_username,
            "mode": "MTProto" if bridge.settings.use_mtproto else "BotAPI",
            "max_file_size_mb": bridge.settings.effective_max_file_size_mb,
        }

    @app.get("/api/stats", dependencies=[Depends(verify_api_key)])
    async def get_stats():
        snap = await bridge.db.get_stats()
        paused = await bridge.db.is_bot_paused()
        def_vid, def_mb = await bridge.db.get_default_quotas()
        return {
            "bot_name": bridge.settings.bot_name,
            "bot_username": bridge.bot_username,
            "mode": "MTProto" if bridge.settings.use_mtproto else "BotAPI",
            "max_file_size_mb": bridge.settings.effective_max_file_size_mb,
            "paused": paused,
            "total_users": snap.total_users,
            "users_24h": snap.users_24h,
            "total_downloads": snap.total_downloads,
            "downloads_24h": snap.downloads_24h,
            "failed_downloads": snap.failed_downloads,
            "active_jobs": bridge.rate_limiter.active_jobs,
            "max_concurrent_downloads": bridge.settings.max_concurrent_downloads,
            "by_platform": snap.by_platform,
            "default_quota": {
                "video_limit": def_vid,
                "mb_limit": def_mb,
            },
        }

    @app.post("/api/bot/pause", dependencies=[Depends(verify_api_key)])
    async def pause_bot():
        await bridge.db.set_bot_paused(True)
        return {"ok": True, "paused": True}

    @app.post("/api/bot/resume", dependencies=[Depends(verify_api_key)])
    async def resume_bot():
        await bridge.db.set_bot_paused(False)
        return {"ok": True, "paused": False}

    @app.get("/api/settings/quota", dependencies=[Depends(verify_api_key)])
    async def get_default_quota():
        vid, mb = await bridge.db.get_default_quotas()
        return {"video_limit": vid, "mb_limit": mb}

    @app.put("/api/settings/quota", dependencies=[Depends(verify_api_key)])
    async def update_default_quota(payload: DefaultQuotaPayload):
        await bridge.db.set_default_quotas(payload.video_limit, payload.mb_limit)
        return {
            "ok": True,
            "video_limit": payload.video_limit,
            "mb_limit": payload.mb_limit,
        }

    @app.get("/api/users", dependencies=[Depends(verify_api_key)])
    async def list_users(
        page: int = Query(default=1, ge=1),
        limit: int = Query(default=30, ge=1, le=100),
        search: str = Query(default=""),
    ):
        offset = (page - 1) * limit
        items, total = await bridge.db.get_users_download_summary(
            limit=limit, offset=offset, search=search
        )
        enriched = []
        for u in items:
            q = await bridge.db.get_user_quota_status(u.user_id)
            enriched.append(
                {
                    "user_id": u.user_id,
                    "username": u.username,
                    "first_name": u.first_name,
                    "language": u.language,
                    "is_admin": u.user_id in bridge.settings.admin_ids,
                    "success_count": u.success_count,
                    "failed_count": u.failed_count,
                    "total_bytes": u.total_bytes,
                    "quota": {
                        "video_limit": q.video_limit,
                        "mb_limit": q.mb_limit,
                        "used_videos_24h": q.used_videos_24h,
                        "used_bytes_24h": q.used_bytes_24h,
                        "is_custom": q.is_custom,
                    },
                }
            )
        return {
            "page": page,
            "limit": limit,
            "total": total,
            "items": enriched,
        }

    @app.get("/api/users/{user_id}", dependencies=[Depends(verify_api_key)])
    async def get_user(user_id: int):
        detail = await bridge.db.get_user_detail(user_id)
        if not detail:
            raise HTTPException(status_code=404, detail="User not found")
        s = detail.summary
        q = detail.quota
        return {
            "user_id": s.user_id,
            "username": s.username,
            "first_name": s.first_name,
            "language": s.language,
            "is_admin": s.user_id in bridge.settings.admin_ids,
            "success_count": s.success_count,
            "failed_count": s.failed_count,
            "total_bytes": s.total_bytes,
            "by_platform": detail.by_platform,
            "quota": {
                "video_limit": q.video_limit,
                "mb_limit": q.mb_limit,
                "used_videos_24h": q.used_videos_24h,
                "used_bytes_24h": q.used_bytes_24h,
                "is_custom": q.is_custom,
            },
            "recent_downloads": detail.recent_downloads,
        }

    @app.put("/api/users/{user_id}/quota", dependencies=[Depends(verify_api_key)])
    async def update_user_quota(user_id: int, payload: QuotaUpdatePayload):
        if payload.reset:
            await bridge.db.set_user_quota(user_id, None, None)
        else:
            vid = 0 if payload.video_limit is None else payload.video_limit
            mb = 0 if payload.mb_limit is None else payload.mb_limit
            await bridge.db.set_user_quota(user_id, vid, mb)
        q = await bridge.db.get_user_quota_status(user_id)
        return {
            "ok": True,
            "quota": {
                "video_limit": q.video_limit,
                "mb_limit": q.mb_limit,
                "used_videos_24h": q.used_videos_24h,
                "used_bytes_24h": q.used_bytes_24h,
                "is_custom": q.is_custom,
            },
        }

    @app.get("/api/history", dependencies=[Depends(verify_api_key)])
    async def list_history(
        user_id: Optional[int] = Query(default=None),
        page: int = Query(default=1, ge=1),
        limit: int = Query(default=25, ge=1, le=100),
    ):
        offset = (page - 1) * limit
        items, total = await bridge.db.get_download_history(
            user_id=user_id, limit=limit, offset=offset
        )
        return {
            "page": page,
            "limit": limit,
            "total": total,
            "items": [
                {
                    "id": it.id,
                    "user_id": it.user_id,
                    "first_name": it.first_name,
                    "username": it.username,
                    "platform": it.platform,
                    "title": it.title,
                    "url": it.url,
                    "media_type": it.media_type,
                    "quality": it.quality,
                    "file_size_bytes": it.file_size_bytes,
                    "status": it.status,
                    "created_at": it.created_at,
                }
                for it in items
            ],
        }

    @app.post("/api/broadcast", dependencies=[Depends(verify_api_key)])
    async def send_broadcast(payload: BroadcastPayload):
        if bridge.broadcast_fn is None:
            raise HTTPException(
                status_code=503, detail="Bot broadcast handler is not ready yet."
            )
        sent, failed = await bridge.broadcast_fn(payload.text.strip())
        return {
            "ok": True,
            "sent": sent,
            "failed": failed,
            "total": sent + failed,
        }

    # Serve compiled Flutter Web panel at root if built
    web_dir = bridge.settings.web_panel_dir
    if web_dir.is_dir() and (web_dir / "index.html").is_file():
        app.mount("/", StaticFiles(directory=str(web_dir), html=True), name="web_panel")
    else:
        @app.get("/")
        async def root_info():
            return {
                "service": f"{bridge.settings.bot_name} Admin API",
                "status": "running",
                "hint": "Use Ali Tube Control app or build web_panel to access the UI.",
            }

    return app
