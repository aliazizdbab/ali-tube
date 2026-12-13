from __future__ import annotations

import csv
import datetime
import hmac
import io
import logging
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Dict, List, Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from bot.config import Settings
from bot.database import ALL_PLATFORMS, Database
from bot.rate_limiter import RateLimiter
from bot.services.tunnel import CloudflareTunnelManager

logger = logging.getLogger(__name__)


@dataclass
class BotRuntimeBridge:
    settings: Settings
    db: Database
    rate_limiter: RateLimiter
    tunnel: Optional[CloudflareTunnelManager] = None
    bot_username: str = ""
    broadcast_fn: Optional[Callable[[str], Awaitable[tuple[int, int]]]] = None
    send_user_msg_fn: Optional[Callable[[int, str], Awaitable[bool]]] = None


class QuotaUpdatePayload(BaseModel):
    video_limit: Optional[int] = Field(default=None, ge=0)
    mb_limit: Optional[int] = Field(default=None, ge=0)
    max_file_mb: Optional[int] = Field(default=None, ge=0)
    max_duration_min: Optional[int] = Field(default=None, ge=0)
    max_resolution: Optional[int] = Field(default=None, ge=0)
    reset: bool = False


class DefaultQuotaPayload(BaseModel):
    video_limit: int = Field(ge=0)
    mb_limit: int = Field(ge=0)


class BanPayload(BaseModel):
    banned: bool
    reason: str = Field(default="", max_length=300)


class ApprovalPayload(BaseModel):
    status: str = Field(pattern="^(approved|rejected|pending)$")


class MessagePayload(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


class BroadcastPayload(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


class AddAdminPayload(BaseModel):
    user_id: int = Field(gt=0)
    note: str = Field(default="", max_length=120)


class CookiePayload(BaseModel):
    content: str = Field(min_length=1, max_length=500_000)


class RuntimeSettingsPayload(BaseModel):
    bot_paused: Optional[bool] = None
    approval_required: Optional[bool] = None
    enabled_platforms: Optional[Dict[str, bool]] = None
    default_daily_video_limit: Optional[int] = Field(default=None, ge=0)
    default_daily_mb_limit: Optional[int] = Field(default=None, ge=0)
    default_max_file_mb: Optional[int] = Field(default=None, ge=0)
    default_max_duration_min: Optional[int] = Field(default=None, ge=0)
    default_max_resolution: Optional[int] = Field(default=None, ge=0)
    blocked_keywords: Optional[List[str]] = None
    cache_enabled: Optional[bool] = None
    max_concurrent_downloads: Optional[int] = Field(default=None, ge=1, le=20)
    rate_limit_count: Optional[int] = Field(default=None, ge=1, le=200)
    rate_limit_window_seconds: Optional[int] = Field(default=None, ge=5, le=3600)
    welcome_message_ar: Optional[str] = None
    welcome_message_en: Optional[str] = None
    maintenance_message_ar: Optional[str] = None
    maintenance_message_en: Optional[str] = None
    notify_new_user: Optional[bool] = None
    notify_approval_request: Optional[bool] = None
    notify_large_file_mb: Optional[int] = Field(default=None, ge=0)
    tunnel_auto_start: Optional[bool] = None
    tunnel_token: Optional[str] = None


def create_admin_app(bridge: BotRuntimeBridge) -> FastAPI:
    app = FastAPI(title=f"{bridge.settings.bot_name} Control API", version="2.0.0")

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

    def _tunnel_dict() -> Dict[str, Any]:
        if not bridge.tunnel:
            return {
                "running": False,
                "url": "",
                "mode": "quick",
                "started_at": 0.0,
                "error": "Tunnel manager unavailable",
                "binary_found": False,
            }
        st = bridge.tunnel.get_status()
        return {
            "running": st.running,
            "url": st.url,
            "mode": st.mode,
            "started_at": st.started_at,
            "error": st.error,
            "binary_found": st.binary_found,
        }

    # ------------------------------------------------------------------
    # Health, Stats & Live Runtime Settings
    # ------------------------------------------------------------------

    @app.get("/api/ping", dependencies=[Depends(verify_api_key)])
    async def ping():
        return {
            "ok": True,
            "version": "2.0.0",
            "bot_name": bridge.settings.bot_name,
            "bot_username": bridge.bot_username,
            "mode": "MTProto" if bridge.settings.use_mtproto else "BotAPI",
            "max_file_size_mb": bridge.settings.effective_max_file_size_mb,
        }

    @app.get("/api/stats", dependencies=[Depends(verify_api_key)])
    async def get_stats():
        snap = await bridge.db.get_stats()
        rt = await bridge.db.get_runtime_settings()
        return {
            "bot_name": bridge.settings.bot_name,
            "bot_username": bridge.bot_username,
            "mode": "MTProto" if bridge.settings.use_mtproto else "BotAPI",
            "max_file_size_mb": bridge.settings.effective_max_file_size_mb,
            "paused": rt.bot_paused,
            "approval_required": rt.approval_required,
            "total_users": snap.total_users,
            "users_24h": snap.users_24h,
            "pending_users": snap.pending_users,
            "banned_users": snap.banned_users,
            "total_downloads": snap.total_downloads,
            "downloads_24h": snap.downloads_24h,
            "failed_downloads": snap.failed_downloads,
            "cache_entries": snap.cache_entries,
            "cache_hits": snap.cache_hits,
            "cache_saved_bytes": snap.cache_saved_bytes,
            "active_jobs": bridge.rate_limiter.active_jobs,
            "max_concurrent_downloads": bridge.rate_limiter.max_concurrent,
            "by_platform": snap.by_platform,
            "default_quota": {
                "video_limit": rt.default_daily_video_limit,
                "mb_limit": rt.default_daily_mb_limit,
            },
            "runtime_settings": rt.to_dict(),
            "tunnel": _tunnel_dict(),
        }

    @app.post("/api/bot/pause", dependencies=[Depends(verify_api_key)])
    async def pause_bot():
        await bridge.db.set_bot_paused(True)
        return {"ok": True, "paused": True}

    @app.post("/api/bot/resume", dependencies=[Depends(verify_api_key)])
    async def resume_bot():
        await bridge.db.set_bot_paused(False)
        return {"ok": True, "paused": False}

    @app.get("/api/settings", dependencies=[Depends(verify_api_key)])
    async def get_runtime_settings():
        rt = await bridge.db.get_runtime_settings()
        return rt.to_dict()

    @app.put("/api/settings", dependencies=[Depends(verify_api_key)])
    async def put_runtime_settings(payload: RuntimeSettingsPayload):
        updates = payload.model_dump(exclude_none=True)
        rt = await bridge.db.update_runtime_settings(updates)
        bridge.rate_limiter.update_limits(
            max_concurrent=rt.max_concurrent_downloads,
            max_requests=rt.rate_limit_count,
            window_seconds=rt.rate_limit_window_seconds,
        )
        return {"ok": True, "settings": rt.to_dict()}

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

    # ------------------------------------------------------------------
    # Users, Quotas, Moderation, Approvals & Direct Messages
    # ------------------------------------------------------------------

    @app.get("/api/users", dependencies=[Depends(verify_api_key)])
    async def list_users(
        page: int = Query(default=1, ge=1),
        limit: int = Query(default=30, ge=1, le=100),
        search: str = Query(default=""),
        filter_by: str = Query(default="all"),
        sort_by: str = Query(default="downloads"),
    ):
        offset = (page - 1) * limit
        items, total = await bridge.db.get_users_download_summary(
            limit=limit,
            offset=offset,
            search=search,
            filter_by=filter_by,
            sort_by=sort_by,
            owner_ids=bridge.settings.admin_ids,
        )
        all_admins = await bridge.db.get_all_admin_ids(bridge.settings.admin_ids)
        enriched = []
        for u in items:
            q = await bridge.db.get_user_quota_status(u.user_id)
            enriched.append(
                {
                    "user_id": u.user_id,
                    "username": u.username,
                    "first_name": u.first_name,
                    "language": u.language,
                    "is_owner": u.user_id in bridge.settings.admin_ids,
                    "is_admin": u.user_id in all_admins,
                    "is_banned": u.is_banned,
                    "ban_reason": u.ban_reason,
                    "approval_status": u.approval_status,
                    "created_at": u.created_at,
                    "last_seen": u.last_seen,
                    "success_count": u.success_count,
                    "failed_count": u.failed_count,
                    "total_bytes": u.total_bytes,
                    "quota": {
                        "video_limit": q.video_limit,
                        "mb_limit": q.mb_limit,
                        "max_file_mb": q.max_file_mb,
                        "max_duration_min": q.max_duration_min,
                        "max_resolution": q.max_resolution,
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
        is_adm = await bridge.db.is_admin(s.user_id, bridge.settings.admin_ids)
        return {
            "user_id": s.user_id,
            "username": s.username,
            "first_name": s.first_name,
            "language": s.language,
            "is_owner": s.user_id in bridge.settings.admin_ids,
            "is_admin": is_adm,
            "is_banned": s.is_banned,
            "ban_reason": s.ban_reason,
            "approval_status": s.approval_status,
            "success_count": s.success_count,
            "failed_count": s.failed_count,
            "total_bytes": s.total_bytes,
            "by_platform": detail.by_platform,
            "quota": {
                "video_limit": q.video_limit,
                "mb_limit": q.mb_limit,
                "max_file_mb": q.max_file_mb,
                "max_duration_min": q.max_duration_min,
                "max_resolution": q.max_resolution,
                "used_videos_24h": q.used_videos_24h,
                "used_bytes_24h": q.used_bytes_24h,
                "is_custom": q.is_custom,
            },
            "recent_downloads": detail.recent_downloads,
        }

    @app.put("/api/users/{user_id}/quota", dependencies=[Depends(verify_api_key)])
    async def update_user_quota(user_id: int, payload: QuotaUpdatePayload):
        if payload.reset:
            await bridge.db.set_user_quota(user_id, None, None, reset=True)
        else:
            await bridge.db.set_user_quota(
                user_id,
                video_limit=payload.video_limit,
                mb_limit=payload.mb_limit,
                max_file_mb=payload.max_file_mb,
                max_duration_min=payload.max_duration_min,
                max_resolution=payload.max_resolution,
            )
        q = await bridge.db.get_user_quota_status(user_id)
        return {
            "ok": True,
            "quota": {
                "video_limit": q.video_limit,
                "mb_limit": q.mb_limit,
                "max_file_mb": q.max_file_mb,
                "max_duration_min": q.max_duration_min,
                "max_resolution": q.max_resolution,
                "used_videos_24h": q.used_videos_24h,
                "used_bytes_24h": q.used_bytes_24h,
                "is_custom": q.is_custom,
            },
        }

    @app.post("/api/users/{user_id}/ban", dependencies=[Depends(verify_api_key)])
    async def ban_user(user_id: int, payload: BanPayload):
        if user_id in bridge.settings.admin_ids:
            raise HTTPException(status_code=400, detail="Cannot ban primary owner.")
        await bridge.db.set_user_ban(user_id, payload.banned, payload.reason)
        return {"ok": True, "user_id": user_id, "banned": payload.banned}

    @app.post("/api/users/{user_id}/approval", dependencies=[Depends(verify_api_key)])
    async def set_approval(user_id: int, payload: ApprovalPayload):
        await bridge.db.set_user_approval(user_id, payload.status)
        if bridge.send_user_msg_fn and payload.status in ("approved", "rejected"):
            msg = (
                f"✅ تمت الموافقة على حسابك في {bridge.settings.bot_name}! يمكنك الآن إرسال الروابط."
                if payload.status == "approved"
                else f"⛔ تم رفض طلب انضمامك إلى {bridge.settings.bot_name}."
            )
            try:
                await bridge.send_user_msg_fn(user_id, msg)
            except Exception:
                pass
        return {"ok": True, "user_id": user_id, "approval_status": payload.status}

    @app.post("/api/users/{user_id}/message", dependencies=[Depends(verify_api_key)])
    async def send_direct_message(user_id: int, payload: MessagePayload):
        if not bridge.send_user_msg_fn:
            raise HTTPException(status_code=503, detail="Bot messaging handler not ready.")
        ok = await bridge.send_user_msg_fn(user_id, payload.text.strip())
        if not ok:
            raise HTTPException(
                status_code=502,
                detail="Failed to deliver message (user may have blocked the bot).",
            )
        return {"ok": True}

    # ------------------------------------------------------------------
    # Multi-Admin Management
    # ------------------------------------------------------------------

    @app.get("/api/admins", dependencies=[Depends(verify_api_key)])
    async def list_admins():
        extras = await bridge.db.list_extra_admins()
        return {
            "owners": sorted(bridge.settings.admin_ids),
            "admins": extras,
        }

    @app.post("/api/admins", dependencies=[Depends(verify_api_key)])
    async def add_admin(payload: AddAdminPayload):
        await bridge.db.add_admin(payload.user_id, added_by=0, note=payload.note)
        return {"ok": True, "user_id": payload.user_id}

    @app.delete("/api/admins/{user_id}", dependencies=[Depends(verify_api_key)])
    async def delete_admin(user_id: int):
        if user_id in bridge.settings.admin_ids:
            raise HTTPException(
                status_code=400, detail="Cannot remove primary owner defined in .env."
            )
        removed = await bridge.db.remove_admin(user_id)
        return {"ok": True, "removed": removed}

    # ------------------------------------------------------------------
    # History, Filtering, Sorting & CSV Export
    # ------------------------------------------------------------------

    @app.get("/api/history", dependencies=[Depends(verify_api_key)])
    async def list_history(
        user_id: Optional[int] = Query(default=None),
        platform: Optional[str] = Query(default=None),
        status: Optional[str] = Query(default=None),
        search: str = Query(default=""),
        date_range: str = Query(default="all"),
        sort_by: str = Query(default="date_desc"),
        page: int = Query(default=1, ge=1),
        limit: int = Query(default=25, ge=1, le=100),
    ):
        offset = (page - 1) * limit
        items, total = await bridge.db.get_download_history(
            user_id=user_id,
            platform=platform,
            status=status,
            search=search,
            date_range=date_range,
            sort_by=sort_by,
            limit=limit,
            offset=offset,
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
                    "channel": it.channel,
                    "url": it.url,
                    "media_type": it.media_type,
                    "quality": it.quality,
                    "file_size_bytes": it.file_size_bytes,
                    "status": it.status,
                    "from_cache": it.from_cache,
                    "created_at": it.created_at,
                }
                for it in items
            ],
        }

    @app.get("/api/export/history.csv", dependencies=[Depends(verify_api_key)])
    async def export_history_csv(
        user_id: Optional[int] = Query(default=None),
        platform: Optional[str] = Query(default=None),
        status: Optional[str] = Query(default=None),
        search: str = Query(default=""),
        date_range: str = Query(default="all"),
        sort_by: str = Query(default="date_desc"),
    ):
        items, _ = await bridge.db.get_download_history(
            user_id=user_id,
            platform=platform,
            status=status,
            search=search,
            date_range=date_range,
            sort_by=sort_by,
            limit=5000,
            offset=0,
        )
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            [
                "ID",
                "Date",
                "User ID",
                "Name",
                "Username",
                "Platform",
                "Channel",
                "Title",
                "Quality",
                "Size (MB)",
                "Status",
                "From Cache",
                "URL",
            ]
        )
        for it in items:
            dt = datetime.datetime.fromtimestamp(it.created_at).strftime(
                "%Y-%m-%d %H:%M:%S"
            )
            writer.writerow(
                [
                    it.id,
                    dt,
                    it.user_id,
                    it.first_name,
                    it.username,
                    it.platform,
                    it.channel,
                    it.title,
                    it.quality,
                    round(it.file_size_bytes / (1024 * 1024), 2),
                    it.status,
                    "yes" if it.from_cache else "no",
                    it.url,
                ]
            )
        # UTF-8 BOM for clean Arabic display in Excel
        content = ("\ufeff" + buf.getvalue()).encode("utf-8")
        return Response(
            content=content,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="ali_tube_history.csv"'},
        )

    @app.get("/api/export/users.csv", dependencies=[Depends(verify_api_key)])
    async def export_users_csv():
        items, _ = await bridge.db.get_users_download_summary(limit=5000, offset=0)
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            [
                "User ID",
                "Name",
                "Username",
                "Language",
                "Approval",
                "Banned",
                "Successful Downloads",
                "Failed Downloads",
                "Total MB",
            ]
        )
        for u in items:
            writer.writerow(
                [
                    u.user_id,
                    u.first_name,
                    u.username,
                    u.language,
                    u.approval_status,
                    "yes" if u.is_banned else "no",
                    u.success_count,
                    u.failed_count,
                    round(u.total_bytes / (1024 * 1024), 2),
                ]
            )
        content = ("\ufeff" + buf.getvalue()).encode("utf-8")
        return Response(
            content=content,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="ali_tube_users.csv"'},
        )

    # ------------------------------------------------------------------
    # Live Active Jobs, Cache, Cookies & Cloudflare Tunnel
    # ------------------------------------------------------------------

    @app.get("/api/jobs", dependencies=[Depends(verify_api_key)])
    async def list_jobs():
        return {"items": [j.to_dict() for j in bridge.rate_limiter.list_jobs()]}

    @app.post("/api/jobs/{job_id}/cancel", dependencies=[Depends(verify_api_key)])
    async def cancel_job(job_id: str):
        ok = bridge.rate_limiter.cancel_job(job_id)
        if not ok:
            raise HTTPException(status_code=404, detail="Job not found or already finished.")
        return {"ok": True, "job_id": job_id}

    @app.post("/api/cache/clear", dependencies=[Depends(verify_api_key)])
    async def clear_cache():
        deleted = await bridge.db.clear_media_cache()
        return {"ok": True, "deleted": deleted}

    @app.get("/api/cookies", dependencies=[Depends(verify_api_key)])
    async def list_cookies():
        result = []
        for p in ALL_PLATFORMS:
            f = bridge.settings.cookies_dir / f"{p}.txt"
            exists = f.is_file() and f.stat().st_size > 0
            result.append(
                {
                    "platform": p,
                    "exists": exists,
                    "size_bytes": f.stat().st_size if exists else 0,
                    "updated_at": f.stat().st_mtime if exists else 0.0,
                }
            )
        return {"items": result}

    @app.put("/api/cookies/{platform}", dependencies=[Depends(verify_api_key)])
    async def upload_cookie(platform: str, payload: CookiePayload):
        p = platform.lower().strip()
        if p not in ALL_PLATFORMS:
            raise HTTPException(status_code=400, detail="Unsupported platform.")
        bridge.settings.cookies_dir.mkdir(parents=True, exist_ok=True)
        dest = bridge.settings.cookies_dir / f"{p}.txt"
        dest.write_text(payload.content, encoding="utf-8")
        return {"ok": True, "platform": p, "size_bytes": dest.stat().st_size}

    @app.delete("/api/cookies/{platform}", dependencies=[Depends(verify_api_key)])
    async def delete_cookie(platform: str):
        p = platform.lower().strip()
        if p not in ALL_PLATFORMS:
            raise HTTPException(status_code=400, detail="Unsupported platform.")
        dest = bridge.settings.cookies_dir / f"{p}.txt"
        if dest.is_file():
            dest.unlink()
        return {"ok": True, "platform": p}

    @app.get("/api/tunnel", dependencies=[Depends(verify_api_key)])
    async def get_tunnel():
        return _tunnel_dict()

    @app.post("/api/tunnel/start", dependencies=[Depends(verify_api_key)])
    async def start_tunnel():
        if not bridge.tunnel:
            raise HTTPException(status_code=503, detail="Tunnel manager not available.")
        rt = await bridge.db.get_runtime_settings()
        await bridge.tunnel.start(token_override=rt.tunnel_token)
        return _tunnel_dict()

    @app.post("/api/tunnel/stop", dependencies=[Depends(verify_api_key)])
    async def stop_tunnel():
        if not bridge.tunnel:
            raise HTTPException(status_code=503, detail="Tunnel manager not available.")
        await bridge.tunnel.stop()
        return _tunnel_dict()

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

    web_dir = bridge.settings.web_panel_dir
    if web_dir.is_dir() and (web_dir / "index.html").is_file():
        app.mount("/", StaticFiles(directory=str(web_dir), html=True), name="web_panel")
    else:
        @app.get("/")
        async def root_info():
            return {
                "service": f"{bridge.settings.bot_name} Admin API v2.0",
                "status": "running",
            }

    return app
