from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

import aiosqlite

ALL_PLATFORMS = ("youtube", "instagram", "threads", "tiktok", "snapchat")


@dataclass
class StatsSnapshot:
    total_users: int
    users_24h: int
    pending_users: int
    banned_users: int
    total_downloads: int
    downloads_24h: int
    failed_downloads: int
    cache_entries: int
    cache_hits: int
    cache_saved_bytes: int
    by_platform: Dict[str, int]


@dataclass
class UserDownloadSummary:
    user_id: int
    username: str
    first_name: str
    language: str
    success_count: int
    failed_count: int
    total_bytes: int
    is_banned: bool = False
    ban_reason: str = ""
    approval_status: str = "approved"
    created_at: float = 0.0
    last_seen: float = 0.0


@dataclass
class UserQuotaStatus:
    user_id: int
    video_limit: int            # 0 = unlimited (24h)
    mb_limit: int               # 0 = unlimited (24h)
    max_file_mb: int            # 0 = use bot global cap
    max_duration_min: int       # 0 = unlimited
    max_resolution: int         # 0 = unlimited
    used_videos_24h: int
    used_bytes_24h: int
    is_custom: bool

    @property
    def used_mb_24h(self) -> float:
        return self.used_bytes_24h / (1024 * 1024)

    @property
    def remaining_videos(self) -> Optional[int]:
        if self.video_limit <= 0:
            return None
        return max(0, self.video_limit - self.used_videos_24h)

    @property
    def remaining_mb(self) -> Optional[float]:
        if self.mb_limit <= 0:
            return None
        return max(0.0, self.mb_limit - self.used_mb_24h)

    @property
    def video_exceeded(self) -> bool:
        return self.video_limit > 0 and self.used_videos_24h >= self.video_limit

    @property
    def mb_exceeded(self) -> bool:
        return self.mb_limit > 0 and self.used_bytes_24h >= self.mb_limit * 1024 * 1024


@dataclass
class DownloadHistoryItem:
    id: int
    user_id: int
    first_name: str
    username: str
    platform: str
    title: str
    channel: str
    url: str
    media_type: str
    quality: str
    file_size_bytes: int
    status: str
    from_cache: bool
    created_at: float


@dataclass
class UserDetailReport:
    summary: UserDownloadSummary
    by_platform: Dict[str, int]
    recent_downloads: List[Dict[str, object]]
    quota: UserQuotaStatus


@dataclass
class CachedMedia:
    cache_key: str
    platform: str
    url: str
    quality: str
    media_type: str
    title: str
    channel: str
    file_id: str
    file_size_bytes: int
    hits: int = 0
    saved_bytes: int = 0


@dataclass
class RuntimeBotSettings:
    bot_paused: bool = False
    approval_required: bool = False
    enabled_platforms: Dict[str, bool] = field(
        default_factory=lambda: {p: True for p in ALL_PLATFORMS}
    )
    default_daily_video_limit: int = 0
    default_daily_mb_limit: int = 0
    default_max_file_mb: int = 0
    default_max_duration_min: int = 0
    default_max_resolution: int = 0
    blocked_keywords: List[str] = field(default_factory=list)
    cache_enabled: bool = True
    max_concurrent_downloads: int = 3
    rate_limit_count: int = 5
    rate_limit_window_seconds: int = 60
    welcome_message_ar: str = ""
    welcome_message_en: str = ""
    maintenance_message_ar: str = ""
    maintenance_message_en: str = ""
    notify_new_user: bool = True
    notify_approval_request: bool = True
    notify_large_file_mb: int = 100
    tunnel_auto_start: bool = False
    tunnel_token: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "bot_paused": self.bot_paused,
            "approval_required": self.approval_required,
            "enabled_platforms": dict(self.enabled_platforms),
            "default_daily_video_limit": self.default_daily_video_limit,
            "default_daily_mb_limit": self.default_daily_mb_limit,
            "default_max_file_mb": self.default_max_file_mb,
            "default_max_duration_min": self.default_max_duration_min,
            "default_max_resolution": self.default_max_resolution,
            "blocked_keywords": list(self.blocked_keywords),
            "cache_enabled": self.cache_enabled,
            "max_concurrent_downloads": self.max_concurrent_downloads,
            "rate_limit_count": self.rate_limit_count,
            "rate_limit_window_seconds": self.rate_limit_window_seconds,
            "welcome_message_ar": self.welcome_message_ar,
            "welcome_message_en": self.welcome_message_en,
            "maintenance_message_ar": self.maintenance_message_ar,
            "maintenance_message_en": self.maintenance_message_en,
            "notify_new_user": self.notify_new_user,
            "notify_approval_request": self.notify_approval_request,
            "notify_large_file_mb": self.notify_large_file_mb,
            "tunnel_auto_start": self.tunnel_auto_start,
            "tunnel_token": self.tunnel_token,
        }


class Database:
    def __init__(
        self,
        db_path: Path,
        default_daily_video_limit: int = 0,
        default_daily_mb_limit: int = 0,
        default_max_concurrent: int = 3,
        default_rate_limit_count: int = 5,
        default_rate_limit_window: int = 60,
        default_tunnel_token: str = "",
    ) -> None:
        self.db_path = db_path
        self._env_default_video_limit = max(0, default_daily_video_limit)
        self._env_default_mb_limit = max(0, default_daily_mb_limit)
        self._env_default_max_concurrent = max(1, default_max_concurrent)
        self._env_default_rate_count = max(1, default_rate_limit_count)
        self._env_default_rate_window = max(5, default_rate_limit_window)
        self._env_default_tunnel_token = default_tunnel_token.strip()
        self._conn: Optional[aiosqlite.Connection] = None

    async def init(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = await aiosqlite.connect(str(self.db_path))
        self._conn.row_factory = aiosqlite.Row
        await self._conn.execute("PRAGMA journal_mode=WAL;")
        await self._conn.execute("PRAGMA foreign_keys=ON;")
        await self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                first_name TEXT,
                language TEXT NOT NULL DEFAULT 'ar',
                daily_video_limit INTEGER DEFAULT NULL,
                daily_mb_limit INTEGER DEFAULT NULL,
                max_file_mb INTEGER DEFAULT NULL,
                max_duration_min INTEGER DEFAULT NULL,
                max_resolution INTEGER DEFAULT NULL,
                is_banned INTEGER NOT NULL DEFAULT 0,
                ban_reason TEXT NOT NULL DEFAULT '',
                approval_status TEXT NOT NULL DEFAULT 'approved',
                created_at REAL NOT NULL,
                last_seen REAL NOT NULL
            );

            CREATE TABLE IF NOT EXISTS bot_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS admins (
                user_id INTEGER PRIMARY KEY,
                added_by INTEGER DEFAULT 0,
                note TEXT DEFAULT '',
                created_at REAL NOT NULL
            );

            CREATE TABLE IF NOT EXISTS downloads (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                platform TEXT NOT NULL,
                title TEXT DEFAULT '',
                channel TEXT DEFAULT '',
                url TEXT NOT NULL,
                media_type TEXT NOT NULL,
                quality TEXT,
                file_size_bytes INTEGER DEFAULT 0,
                status TEXT NOT NULL,
                error TEXT,
                from_cache INTEGER NOT NULL DEFAULT 0,
                created_at REAL NOT NULL
            );

            CREATE TABLE IF NOT EXISTS media_cache (
                cache_key TEXT PRIMARY KEY,
                platform TEXT NOT NULL,
                url TEXT NOT NULL,
                quality TEXT NOT NULL,
                media_type TEXT NOT NULL,
                title TEXT DEFAULT '',
                channel TEXT DEFAULT '',
                file_id TEXT NOT NULL,
                file_size_bytes INTEGER DEFAULT 0,
                hits INTEGER NOT NULL DEFAULT 0,
                saved_bytes INTEGER NOT NULL DEFAULT 0,
                created_at REAL NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_downloads_created_at ON downloads(created_at);
            CREATE INDEX IF NOT EXISTS idx_downloads_platform ON downloads(platform);
            CREATE INDEX IF NOT EXISTS idx_downloads_user_time ON downloads(user_id, created_at);
            """
        )

        # Auto-migrate existing databases seamlessly
        cur = await self._conn.execute("PRAGMA table_info(users)")
        user_cols = {str(r["name"]) for r in await cur.fetchall()}
        migrations_users = {
            "daily_video_limit": "INTEGER DEFAULT NULL",
            "daily_mb_limit": "INTEGER DEFAULT NULL",
            "max_file_mb": "INTEGER DEFAULT NULL",
            "max_duration_min": "INTEGER DEFAULT NULL",
            "max_resolution": "INTEGER DEFAULT NULL",
            "is_banned": "INTEGER NOT NULL DEFAULT 0",
            "ban_reason": "TEXT NOT NULL DEFAULT ''",
            "approval_status": "TEXT NOT NULL DEFAULT 'approved'",
        }
        for col, spec in migrations_users.items():
            if col not in user_cols:
                await self._conn.execute(f"ALTER TABLE users ADD COLUMN {col} {spec}")

        cur = await self._conn.execute("PRAGMA table_info(downloads)")
        dl_cols = {str(r["name"]) for r in await cur.fetchall()}
        migrations_dl = {
            "title": "TEXT DEFAULT ''",
            "channel": "TEXT DEFAULT ''",
            "from_cache": "INTEGER NOT NULL DEFAULT 0",
        }
        for col, spec in migrations_dl.items():
            if col not in dl_cols:
                await self._conn.execute(f"ALTER TABLE downloads ADD COLUMN {col} {spec}")

        await self._conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_downloads_channel ON downloads(channel)"
        )
        await self._conn.commit()

    async def close(self) -> None:
        if self._conn is not None:
            await self._conn.close()
            self._conn = None

    @property
    def conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("Database has not been initialized. Call await db.init().")
        return self._conn

    # ------------------------------------------------------------------
    # Users, Moderation & Approvals
    # ------------------------------------------------------------------

    async def upsert_user(
        self,
        user_id: int,
        username: Optional[str],
        first_name: Optional[str],
        is_admin: bool = False,
    ) -> tuple[str, bool]:
        """Upsert user and return (language, is_new_user)."""
        now = time.time()
        cur = await self.conn.execute(
            "SELECT language FROM users WHERE user_id = ?", (user_id,)
        )
        existing = await cur.fetchone()
        if existing:
            await self.conn.execute(
                """
                UPDATE users
                SET username = ?, first_name = ?, last_seen = ?
                WHERE user_id = ?
                """,
                (username or "", first_name or "", now, user_id),
            )
            await self.conn.commit()
            return str(existing["language"]), False

        runtime = await self.get_runtime_settings()
        initial_status = (
            "approved"
            if (is_admin or not runtime.approval_required)
            else "pending"
        )
        await self.conn.execute(
            """
            INSERT INTO users
                (user_id, username, first_name, language, approval_status, created_at, last_seen)
            VALUES (?, ?, ?, 'ar', ?, ?, ?)
            """,
            (user_id, username or "", first_name or "", initial_status, now, now),
        )
        await self.conn.commit()
        return "ar", True

    async def get_user_record(self, user_id: int) -> Optional[Dict[str, Any]]:
        cur = await self.conn.execute(
            "SELECT * FROM users WHERE user_id = ?", (user_id,)
        )
        row = await cur.fetchone()
        return dict(row) if row else None

    async def get_user_language(self, user_id: int) -> str:
        cur = await self.conn.execute(
            "SELECT language FROM users WHERE user_id = ?", (user_id,)
        )
        row = await cur.fetchone()
        return str(row["language"]) if row else "ar"

    async def set_user_language(self, user_id: int, language: str) -> None:
        lang = language if language in ("ar", "en") else "ar"
        now = time.time()
        await self.conn.execute(
            """
            INSERT INTO users (user_id, username, first_name, language, created_at, last_seen)
            VALUES (?, '', '', ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                language = excluded.language,
                last_seen = excluded.last_seen
            """,
            (user_id, lang, now, now),
        )
        await self.conn.commit()

    async def set_user_ban(
        self, user_id: int, banned: bool, reason: str = ""
    ) -> None:
        now = time.time()
        await self.conn.execute(
            """
            INSERT INTO users (user_id, username, first_name, language, is_banned, ban_reason, created_at, last_seen)
            VALUES (?, '', '', 'ar', ?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                is_banned = excluded.is_banned,
                ban_reason = excluded.ban_reason
            """,
            (user_id, 1 if banned else 0, reason.strip()[:300] if banned else "", now, now),
        )
        await self.conn.commit()

    async def set_user_approval(self, user_id: int, status: str) -> None:
        clean = status if status in ("approved", "pending", "rejected") else "approved"
        now = time.time()
        await self.conn.execute(
            """
            INSERT INTO users (user_id, username, first_name, language, approval_status, created_at, last_seen)
            VALUES (?, '', '', 'ar', ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                approval_status = excluded.approval_status
            """,
            (user_id, clean, now, now),
        )
        await self.conn.commit()

    async def get_pending_users(self, limit: int = 30) -> List[UserDownloadSummary]:
        cur = await self.conn.execute(
            """
            SELECT user_id, username, first_name, language, is_banned, ban_reason, approval_status, created_at, last_seen
            FROM users
            WHERE approval_status = 'pending'
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (limit,),
        )
        return [
            UserDownloadSummary(
                user_id=int(r["user_id"]),
                username=str(r["username"] or ""),
                first_name=str(r["first_name"] or ""),
                language=str(r["language"] or "ar"),
                success_count=0,
                failed_count=0,
                total_bytes=0,
                is_banned=bool(r["is_banned"]),
                ban_reason=str(r["ban_reason"] or ""),
                approval_status=str(r["approval_status"] or "pending"),
                created_at=float(r["created_at"] or 0),
                last_seen=float(r["last_seen"] or 0),
            )
            for r in await cur.fetchall()
        ]

    async def get_all_user_ids(self, only_active: bool = False) -> List[int]:
        if only_active:
            cur = await self.conn.execute(
                "SELECT user_id FROM users WHERE is_banned = 0 AND approval_status = 'approved'"
            )
        else:
            cur = await self.conn.execute("SELECT user_id FROM users")
        return [int(r["user_id"]) for r in await cur.fetchall()]

    # ------------------------------------------------------------------
    # Multi-Admin Management
    # ------------------------------------------------------------------

    async def list_extra_admins(self) -> List[Dict[str, Any]]:
        cur = await self.conn.execute(
            """
            SELECT a.user_id, a.added_by, a.note, a.created_at, u.first_name, u.username
            FROM admins a
            LEFT JOIN users u ON u.user_id = a.user_id
            ORDER BY a.created_at DESC
            """
        )
        return [
            {
                "user_id": int(r["user_id"]),
                "added_by": int(r["added_by"] or 0),
                "note": str(r["note"] or ""),
                "created_at": float(r["created_at"] or 0),
                "first_name": str(r["first_name"] or ""),
                "username": str(r["username"] or ""),
            }
            for r in await cur.fetchall()
        ]

    async def get_extra_admin_ids(self) -> Set[int]:
        cur = await self.conn.execute("SELECT user_id FROM admins")
        return {int(r["user_id"]) for r in await cur.fetchall()}

    async def get_all_admin_ids(self, owner_ids: Set[int]) -> Set[int]:
        extra = await self.get_extra_admin_ids()
        return set(owner_ids) | extra

    async def is_admin(self, user_id: int, owner_ids: Set[int]) -> bool:
        if user_id in owner_ids:
            return True
        cur = await self.conn.execute(
            "SELECT 1 FROM admins WHERE user_id = ?", (user_id,)
        )
        return (await cur.fetchone()) is not None

    async def add_admin(self, user_id: int, added_by: int = 0, note: str = "") -> None:
        now = time.time()
        await self.conn.execute(
            """
            INSERT INTO admins (user_id, added_by, note, created_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET note = excluded.note
            """,
            (user_id, added_by, note.strip()[:120], now),
        )
        # Ensure promoted user is approved & unbanned
        await self.conn.execute(
            "UPDATE users SET approval_status = 'approved', is_banned = 0 WHERE user_id = ?",
            (user_id,),
        )
        await self.conn.commit()

    async def remove_admin(self, user_id: int) -> bool:
        cur = await self.conn.execute(
            "DELETE FROM admins WHERE user_id = ?", (user_id,)
        )
        await self.conn.commit()
        return cur.rowcount > 0

    # ------------------------------------------------------------------
    # Downloads Logging, Stats, Filtering & Sorting
    # ------------------------------------------------------------------

    async def log_download(
        self,
        user_id: int,
        platform: str,
        url: str,
        media_type: str,
        status: str,
        title: str = "",
        channel: str = "",
        quality: str = "",
        file_size_bytes: int = 0,
        error: str = "",
        from_cache: bool = False,
    ) -> None:
        await self.conn.execute(
            """
            INSERT INTO downloads
                (user_id, platform, title, channel, url, media_type, quality, file_size_bytes, status, error, from_cache, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                platform,
                title[:250],
                channel[:160],
                url[:1000],
                media_type,
                quality,
                file_size_bytes,
                status,
                error[:500],
                1 if from_cache else 0,
                time.time(),
            ),
        )
        await self.conn.commit()

    async def get_stats(self) -> StatsSnapshot:
        day_ago = time.time() - 86400

        cur = await self.conn.execute("SELECT COUNT(*) AS c FROM users")
        total_users = int((await cur.fetchone())["c"])

        cur = await self.conn.execute(
            "SELECT COUNT(*) AS c FROM users WHERE created_at >= ?", (day_ago,)
        )
        users_24h = int((await cur.fetchone())["c"])

        cur = await self.conn.execute(
            "SELECT COUNT(*) AS c FROM users WHERE approval_status = 'pending'"
        )
        pending_users = int((await cur.fetchone())["c"])

        cur = await self.conn.execute(
            "SELECT COUNT(*) AS c FROM users WHERE is_banned = 1"
        )
        banned_users = int((await cur.fetchone())["c"])

        cur = await self.conn.execute(
            "SELECT COUNT(*) AS c FROM downloads WHERE status = 'success'"
        )
        total_downloads = int((await cur.fetchone())["c"])

        cur = await self.conn.execute(
            "SELECT COUNT(*) AS c FROM downloads WHERE status = 'success' AND created_at >= ?",
            (day_ago,),
        )
        downloads_24h = int((await cur.fetchone())["c"])

        cur = await self.conn.execute(
            "SELECT COUNT(*) AS c FROM downloads WHERE status = 'failed'"
        )
        failed_downloads = int((await cur.fetchone())["c"])

        cur = await self.conn.execute(
            "SELECT COUNT(*) AS c, COALESCE(SUM(hits), 0) AS h, COALESCE(SUM(saved_bytes), 0) AS sb FROM media_cache"
        )
        c_row = await cur.fetchone()
        cache_entries = int(c_row["c"])
        cache_hits = int(c_row["h"])
        cache_saved_bytes = int(c_row["sb"])

        cur = await self.conn.execute(
            """
            SELECT platform, COUNT(*) AS c
            FROM downloads
            WHERE status = 'success'
            GROUP BY platform
            ORDER BY c DESC
            """
        )
        by_platform = {str(r["platform"]): int(r["c"]) for r in await cur.fetchall()}

        return StatsSnapshot(
            total_users=total_users,
            users_24h=users_24h,
            pending_users=pending_users,
            banned_users=banned_users,
            total_downloads=total_downloads,
            downloads_24h=downloads_24h,
            failed_downloads=failed_downloads,
            cache_entries=cache_entries,
            cache_hits=cache_hits,
            cache_saved_bytes=cache_saved_bytes,
            by_platform=by_platform,
        )

    async def get_users_download_summary(
        self,
        limit: int = 20,
        offset: int = 0,
        search: str = "",
        filter_by: str = "all",
        sort_by: str = "downloads",
        owner_ids: Optional[Set[int]] = None,
    ) -> tuple[List[UserDownloadSummary], int]:
        where_clauses: list[str] = []
        params: list[object] = []

        cleaned = search.strip()
        if cleaned:
            like = f"%{cleaned}%"
            where_clauses.append(
                "(u.first_name LIKE ? OR u.username LIKE ? OR CAST(u.user_id AS TEXT) LIKE ?)"
            )
            params.extend([like, like, like])

        if filter_by == "pending":
            where_clauses.append("u.approval_status = 'pending'")
        elif filter_by == "banned":
            where_clauses.append("u.is_banned = 1")
        elif filter_by == "custom_limits":
            where_clauses.append(
                "(u.daily_video_limit IS NOT NULL OR u.daily_mb_limit IS NOT NULL "
                "OR u.max_file_mb IS NOT NULL OR u.max_duration_min IS NOT NULL OR u.max_resolution IS NOT NULL)"
            )
        elif filter_by == "admins":
            all_admins = await self.get_all_admin_ids(owner_ids or set())
            if all_admins:
                placeholders = ",".join("?" for _ in all_admins)
                where_clauses.append(f"u.user_id IN ({placeholders})")
                params.extend(sorted(all_admins))
            else:
                where_clauses.append("1 = 0")

        where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""

        order_map = {
            "downloads": "success_count DESC, u.last_seen DESC",
            "size": "total_bytes DESC, success_count DESC",
            "recent": "u.last_seen DESC",
            "name": "LOWER(COALESCE(u.first_name, '')) ASC, u.user_id ASC",
        }
        order_sql = order_map.get(sort_by, order_map["downloads"])

        cur = await self.conn.execute(
            f"SELECT COUNT(*) AS c FROM users u {where_sql}", tuple(params)
        )
        total_users = int((await cur.fetchone())["c"])

        cur = await self.conn.execute(
            f"""
            SELECT
                u.user_id,
                u.username,
                u.first_name,
                u.language,
                u.is_banned,
                u.ban_reason,
                u.approval_status,
                u.created_at,
                u.last_seen,
                COALESCE(SUM(CASE WHEN d.status = 'success' THEN 1 ELSE 0 END), 0) AS success_count,
                COALESCE(SUM(CASE WHEN d.status = 'failed' THEN 1 ELSE 0 END), 0) AS failed_count,
                COALESCE(SUM(CASE WHEN d.status = 'success' THEN d.file_size_bytes ELSE 0 END), 0) AS total_bytes
            FROM users u
            LEFT JOIN downloads d ON d.user_id = u.user_id
            {where_sql}
            GROUP BY u.user_id
            ORDER BY {order_sql}
            LIMIT ? OFFSET ?
            """,
            (*params, limit, offset),
        )
        rows = await cur.fetchall()
        items = [
            UserDownloadSummary(
                user_id=int(r["user_id"]),
                username=str(r["username"] or ""),
                first_name=str(r["first_name"] or ""),
                language=str(r["language"] or "ar"),
                success_count=int(r["success_count"]),
                failed_count=int(r["failed_count"]),
                total_bytes=int(r["total_bytes"]),
                is_banned=bool(r["is_banned"]),
                ban_reason=str(r["ban_reason"] or ""),
                approval_status=str(r["approval_status"] or "approved"),
                created_at=float(r["created_at"] or 0),
                last_seen=float(r["last_seen"] or 0),
            )
            for r in rows
        ]
        return items, total_users

    async def get_user_detail(self, user_id: int) -> Optional[UserDetailReport]:
        cur = await self.conn.execute(
            """
            SELECT
                u.user_id,
                u.username,
                u.first_name,
                u.language,
                u.is_banned,
                u.ban_reason,
                u.approval_status,
                u.created_at,
                u.last_seen,
                COALESCE(SUM(CASE WHEN d.status = 'success' THEN 1 ELSE 0 END), 0) AS success_count,
                COALESCE(SUM(CASE WHEN d.status = 'failed' THEN 1 ELSE 0 END), 0) AS failed_count,
                COALESCE(SUM(CASE WHEN d.status = 'success' THEN d.file_size_bytes ELSE 0 END), 0) AS total_bytes
            FROM users u
            LEFT JOIN downloads d ON d.user_id = u.user_id
            WHERE u.user_id = ?
            GROUP BY u.user_id
            """,
            (user_id,),
        )
        row = await cur.fetchone()
        if not row:
            return None

        summary = UserDownloadSummary(
            user_id=int(row["user_id"]),
            username=str(row["username"] or ""),
            first_name=str(row["first_name"] or ""),
            language=str(row["language"] or "ar"),
            success_count=int(row["success_count"]),
            failed_count=int(row["failed_count"]),
            total_bytes=int(row["total_bytes"]),
            is_banned=bool(row["is_banned"]),
            ban_reason=str(row["ban_reason"] or ""),
            approval_status=str(row["approval_status"] or "approved"),
            created_at=float(row["created_at"] or 0),
            last_seen=float(row["last_seen"] or 0),
        )

        cur = await self.conn.execute(
            """
            SELECT platform, COUNT(*) AS c
            FROM downloads
            WHERE user_id = ? AND status = 'success'
            GROUP BY platform
            ORDER BY c DESC
            """,
            (user_id,),
        )
        by_platform = {str(r["platform"]): int(r["c"]) for r in await cur.fetchall()}

        cur = await self.conn.execute(
            """
            SELECT platform, title, channel, media_type, quality, file_size_bytes, status, url, from_cache, created_at
            FROM downloads
            WHERE user_id = ?
            ORDER BY created_at DESC
            LIMIT 8
            """,
            (user_id,),
        )
        recent = [dict(r) for r in await cur.fetchall()]
        quota = await self.get_user_quota_status(user_id)
        return UserDetailReport(
            summary=summary,
            by_platform=by_platform,
            recent_downloads=recent,
            quota=quota,
        )

    async def get_download_history(
        self,
        user_id: Optional[int] = None,
        platform: Optional[str] = None,
        status: Optional[str] = None,
        search: str = "",
        date_range: str = "all",
        sort_by: str = "date_desc",
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[List[DownloadHistoryItem], int]:
        where_clauses: list[str] = []
        params: list[object] = []

        if user_id is not None:
            where_clauses.append("d.user_id = ?")
            params.append(user_id)

        if platform and platform.lower() in ALL_PLATFORMS:
            where_clauses.append("d.platform = ?")
            params.append(platform.lower())

        if status in ("success", "failed"):
            where_clauses.append("d.status = ?")
            params.append(status)

        cleaned = search.strip()
        if cleaned:
            like = f"%{cleaned}%"
            where_clauses.append(
                "(d.title LIKE ? OR d.channel LIKE ? OR d.url LIKE ? "
                "OR u.first_name LIKE ? OR u.username LIKE ? OR CAST(d.user_id AS TEXT) LIKE ?)"
            )
            params.extend([like, like, like, like, like, like])

        now = time.time()
        if date_range == "today":
            where_clauses.append("d.created_at >= ?")
            params.append(now - 86400)
        elif date_range == "7d":
            where_clauses.append("d.created_at >= ?")
            params.append(now - 7 * 86400)
        elif date_range == "30d":
            where_clauses.append("d.created_at >= ?")
            params.append(now - 30 * 86400)

        where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""

        order_map = {
            "date_desc": "d.created_at DESC",
            "date_asc": "d.created_at ASC",
            "platform": "d.platform ASC, d.created_at DESC",
            "user": "LOWER(COALESCE(u.first_name, '')) ASC, d.user_id ASC, d.created_at DESC",
            "channel": "LOWER(COALESCE(d.channel, '')) ASC, d.created_at DESC",
            "size": "d.file_size_bytes DESC, d.created_at DESC",
        }
        order_sql = order_map.get(sort_by, order_map["date_desc"])

        cur = await self.conn.execute(
            f"""
            SELECT COUNT(*) AS c
            FROM downloads d
            LEFT JOIN users u ON u.user_id = d.user_id
            {where_sql}
            """,
            tuple(params),
        )
        total = int((await cur.fetchone())["c"])

        cur = await self.conn.execute(
            f"""
            SELECT
                d.id, d.user_id, u.first_name, u.username,
                d.platform, d.title, d.channel, d.url, d.media_type,
                d.quality, d.file_size_bytes, d.status, d.from_cache, d.created_at
            FROM downloads d
            LEFT JOIN users u ON u.user_id = d.user_id
            {where_sql}
            ORDER BY {order_sql}
            LIMIT ? OFFSET ?
            """,
            (*params, limit, offset),
        )

        rows = await cur.fetchall()
        items = [
            DownloadHistoryItem(
                id=int(r["id"]),
                user_id=int(r["user_id"]),
                first_name=str(r["first_name"] or ""),
                username=str(r["username"] or ""),
                platform=str(r["platform"]),
                title=str(r["title"] or ""),
                channel=str(r["channel"] or ""),
                url=str(r["url"]),
                media_type=str(r["media_type"]),
                quality=str(r["quality"] or ""),
                file_size_bytes=int(r["file_size_bytes"] or 0),
                status=str(r["status"]),
                from_cache=bool(r["from_cache"]),
                created_at=float(r["created_at"]),
            )
            for r in rows
        ]
        return items, total

    # ------------------------------------------------------------------
    # Media File-ID Cache (0 MB bandwidth reuse)
    # ------------------------------------------------------------------

    async def get_cached_media(self, cache_key: str) -> Optional[CachedMedia]:
        cur = await self.conn.execute(
            "SELECT * FROM media_cache WHERE cache_key = ?", (cache_key,)
        )
        r = await cur.fetchone()
        if not r:
            return None
        return CachedMedia(
            cache_key=str(r["cache_key"]),
            platform=str(r["platform"]),
            url=str(r["url"]),
            quality=str(r["quality"]),
            media_type=str(r["media_type"]),
            title=str(r["title"] or ""),
            channel=str(r["channel"] or ""),
            file_id=str(r["file_id"]),
            file_size_bytes=int(r["file_size_bytes"] or 0),
            hits=int(r["hits"] or 0),
            saved_bytes=int(r["saved_bytes"] or 0),
        )

    async def save_cached_media(
        self,
        cache_key: str,
        platform: str,
        url: str,
        quality: str,
        media_type: str,
        title: str,
        channel: str,
        file_id: str,
        file_size_bytes: int,
    ) -> None:
        if not file_id:
            return
        await self.conn.execute(
            """
            INSERT INTO media_cache
                (cache_key, platform, url, quality, media_type, title, channel, file_id, file_size_bytes, hits, saved_bytes, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?)
            ON CONFLICT(cache_key) DO UPDATE SET
                file_id = excluded.file_id,
                title = excluded.title,
                channel = excluded.channel,
                file_size_bytes = excluded.file_size_bytes
            """,
            (
                cache_key,
                platform,
                url[:1000],
                quality,
                media_type,
                title[:250],
                channel[:160],
                file_id,
                file_size_bytes,
                time.time(),
            ),
        )
        await self.conn.commit()

    async def record_cache_hit(self, cache_key: str, file_size_bytes: int) -> None:
        # Each cache hit saves download + upload (2x file size) on the bot host
        saved = max(0, int(file_size_bytes) * 2)
        await self.conn.execute(
            """
            UPDATE media_cache
            SET hits = hits + 1, saved_bytes = saved_bytes + ?
            WHERE cache_key = ?
            """,
            (saved, cache_key),
        )
        await self.conn.commit()

    async def clear_media_cache(self) -> int:
        cur = await self.conn.execute("DELETE FROM media_cache")
        await self.conn.commit()
        return cur.rowcount

    # ------------------------------------------------------------------
    # Runtime Bot Settings & Quotas
    # ------------------------------------------------------------------

    async def _set_setting(self, key: str, value: str) -> None:
        await self.conn.execute(
            "INSERT INTO bot_settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )

    async def get_runtime_settings(self) -> RuntimeBotSettings:
        cur = await self.conn.execute("SELECT key, value FROM bot_settings")
        raw = {str(r["key"]): str(r["value"]) for r in await cur.fetchall()}

        def _b(key: str, default: bool) -> bool:
            if key not in raw:
                return default
            return raw[key].lower() in ("1", "true", "yes", "on")

        def _i(key: str, default: int, min_val: int = 0) -> int:
            try:
                return max(min_val, int(raw.get(key, default)))
            except Exception:
                return default

        enabled_platforms = {p: True for p in ALL_PLATFORMS}
        if "enabled_platforms" in raw:
            try:
                parsed = json.loads(raw["enabled_platforms"])
                if isinstance(parsed, dict):
                    for p in ALL_PLATFORMS:
                        if p in parsed:
                            enabled_platforms[p] = bool(parsed[p])
            except Exception:
                pass

        blocked_keywords: List[str] = []
        if "blocked_keywords" in raw:
            try:
                parsed_kw = json.loads(raw["blocked_keywords"])
                if isinstance(parsed_kw, list):
                    blocked_keywords = [
                        str(k).strip().lower() for k in parsed_kw if str(k).strip()
                    ]
            except Exception:
                pass

        return RuntimeBotSettings(
            bot_paused=_b("bot_paused", False),
            approval_required=_b("approval_required", False),
            enabled_platforms=enabled_platforms,
            default_daily_video_limit=_i(
                "default_daily_video_limit", self._env_default_video_limit
            ),
            default_daily_mb_limit=_i(
                "default_daily_mb_limit", self._env_default_mb_limit
            ),
            default_max_file_mb=_i("default_max_file_mb", 0),
            default_max_duration_min=_i("default_max_duration_min", 0),
            default_max_resolution=_i("default_max_resolution", 0),
            blocked_keywords=blocked_keywords,
            cache_enabled=_b("cache_enabled", True),
            max_concurrent_downloads=_i(
                "max_concurrent_downloads", self._env_default_max_concurrent, 1
            ),
            rate_limit_count=_i("rate_limit_count", self._env_default_rate_count, 1),
            rate_limit_window_seconds=_i(
                "rate_limit_window_seconds", self._env_default_rate_window, 5
            ),
            welcome_message_ar=raw.get("welcome_message_ar", ""),
            welcome_message_en=raw.get("welcome_message_en", ""),
            maintenance_message_ar=raw.get("maintenance_message_ar", ""),
            maintenance_message_en=raw.get("maintenance_message_en", ""),
            notify_new_user=_b("notify_new_user", True),
            notify_approval_request=_b("notify_approval_request", True),
            notify_large_file_mb=_i("notify_large_file_mb", 100),
            tunnel_auto_start=_b("tunnel_auto_start", False),
            tunnel_token=raw.get("tunnel_token", self._env_default_tunnel_token),
        )

    async def update_runtime_settings(self, updates: Dict[str, Any]) -> RuntimeBotSettings:
        bool_keys = {
            "bot_paused",
            "approval_required",
            "cache_enabled",
            "notify_new_user",
            "notify_approval_request",
            "tunnel_auto_start",
        }
        int_keys = {
            "default_daily_video_limit": 0,
            "default_daily_mb_limit": 0,
            "default_max_file_mb": 0,
            "default_max_duration_min": 0,
            "default_max_resolution": 0,
            "max_concurrent_downloads": 1,
            "rate_limit_count": 1,
            "rate_limit_window_seconds": 5,
            "notify_large_file_mb": 0,
        }
        str_keys = {
            "welcome_message_ar",
            "welcome_message_en",
            "maintenance_message_ar",
            "maintenance_message_en",
            "tunnel_token",
        }

        for k, v in updates.items():
            if v is None:
                continue
            if k in bool_keys:
                await self._set_setting(k, "1" if bool(v) else "0")
            elif k in int_keys:
                await self._set_setting(k, str(max(int_keys[k], int(v))))
            elif k in str_keys:
                await self._set_setting(k, str(v).strip())
            elif k == "enabled_platforms" and isinstance(v, dict):
                current = (await self.get_runtime_settings()).enabled_platforms
                for p in ALL_PLATFORMS:
                    if p in v:
                        current[p] = bool(v[p])
                await self._set_setting("enabled_platforms", json.dumps(current))
            elif k == "blocked_keywords" and isinstance(v, list):
                cleaned = sorted(
                    {str(x).strip().lower() for x in v if str(x).strip()}
                )
                await self._set_setting("blocked_keywords", json.dumps(cleaned, ensure_ascii=False))

        await self.conn.commit()
        return await self.get_runtime_settings()

    # Backwards-compatible convenience helpers
    async def is_bot_paused(self) -> bool:
        return (await self.get_runtime_settings()).bot_paused

    async def set_bot_paused(self, paused: bool) -> None:
        await self.update_runtime_settings({"bot_paused": paused})

    async def get_default_quotas(self) -> tuple[int, int]:
        s = await self.get_runtime_settings()
        return s.default_daily_video_limit, s.default_daily_mb_limit

    async def set_default_quotas(self, video_limit: int, mb_limit: int) -> None:
        await self.update_runtime_settings(
            {
                "default_daily_video_limit": max(0, int(video_limit)),
                "default_daily_mb_limit": max(0, int(mb_limit)),
            }
        )

    async def set_user_quota(
        self,
        user_id: int,
        video_limit: Optional[int],
        mb_limit: Optional[int],
        max_file_mb: Optional[int] = None,
        max_duration_min: Optional[int] = None,
        max_resolution: Optional[int] = None,
        reset: bool = False,
    ) -> None:
        now = time.time()
        if reset:
            vid = mb = mfile = mdur = mres = None
        else:
            vid = None if video_limit is None else max(0, int(video_limit))
            mb = None if mb_limit is None else max(0, int(mb_limit))
            mfile = None if max_file_mb is None else max(0, int(max_file_mb))
            mdur = None if max_duration_min is None else max(0, int(max_duration_min))
            mres = None if max_resolution is None else max(0, int(max_resolution))

        await self.conn.execute(
            """
            INSERT INTO users
                (user_id, username, first_name, language, daily_video_limit, daily_mb_limit, max_file_mb, max_duration_min, max_resolution, created_at, last_seen)
            VALUES (?, '', '', 'ar', ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                daily_video_limit = excluded.daily_video_limit,
                daily_mb_limit = excluded.daily_mb_limit,
                max_file_mb = excluded.max_file_mb,
                max_duration_min = excluded.max_duration_min,
                max_resolution = excluded.max_resolution
            """,
            (user_id, vid, mb, mfile, mdur, mres, now, now),
        )
        await self.conn.commit()

    async def get_user_quota_status(self, user_id: int) -> UserQuotaStatus:
        rt = await self.get_runtime_settings()
        cur = await self.conn.execute(
            """
            SELECT daily_video_limit, daily_mb_limit, max_file_mb, max_duration_min, max_resolution
            FROM users
            WHERE user_id = ?
            """,
            (user_id,),
        )
        row = await cur.fetchone()
        c_vid = row["daily_video_limit"] if row else None
        c_mb = row["daily_mb_limit"] if row else None
        c_file = row["max_file_mb"] if row else None
        c_dur = row["max_duration_min"] if row else None
        c_res = row["max_resolution"] if row else None

        is_custom = any(x is not None for x in (c_vid, c_mb, c_file, c_dur, c_res))
        eff_vid = int(c_vid) if c_vid is not None else rt.default_daily_video_limit
        eff_mb = int(c_mb) if c_mb is not None else rt.default_daily_mb_limit
        eff_file = int(c_file) if c_file is not None else rt.default_max_file_mb
        eff_dur = int(c_dur) if c_dur is not None else rt.default_max_duration_min
        eff_res = int(c_res) if c_res is not None else rt.default_max_resolution

        day_ago = time.time() - 86400
        cur = await self.conn.execute(
            """
            SELECT
                COUNT(*) AS cnt,
                COALESCE(SUM(file_size_bytes), 0) AS total_bytes
            FROM downloads
            WHERE user_id = ? AND status = 'success' AND created_at >= ?
            """,
            (user_id, day_ago),
        )
        usage = await cur.fetchone()
        return UserQuotaStatus(
            user_id=user_id,
            video_limit=eff_vid,
            mb_limit=eff_mb,
            max_file_mb=eff_file,
            max_duration_min=eff_dur,
            max_resolution=eff_res,
            used_videos_24h=int(usage["cnt"]),
            used_bytes_24h=int(usage["total_bytes"]),
            is_custom=is_custom,
        )
