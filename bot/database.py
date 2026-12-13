from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

import aiosqlite


@dataclass
class StatsSnapshot:
    total_users: int
    users_24h: int
    total_downloads: int
    downloads_24h: int
    failed_downloads: int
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


@dataclass
class UserQuotaStatus:
    user_id: int
    video_limit: int       # 0 = unlimited
    mb_limit: int          # 0 = unlimited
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
    url: str
    media_type: str
    quality: str
    file_size_bytes: int
    status: str
    created_at: float


@dataclass
class UserDetailReport:
    summary: UserDownloadSummary
    by_platform: Dict[str, int]
    recent_downloads: List[Dict[str, object]]
    quota: UserQuotaStatus


class Database:
    def __init__(
        self,
        db_path: Path,
        default_daily_video_limit: int = 0,
        default_daily_mb_limit: int = 0,
    ) -> None:
        self.db_path = db_path
        self._env_default_video_limit = max(0, default_daily_video_limit)
        self._env_default_mb_limit = max(0, default_daily_mb_limit)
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
                created_at REAL NOT NULL,
                last_seen REAL NOT NULL
            );

            CREATE TABLE IF NOT EXISTS bot_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS downloads (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                platform TEXT NOT NULL,
                title TEXT DEFAULT '',
                url TEXT NOT NULL,
                media_type TEXT NOT NULL,
                quality TEXT,
                file_size_bytes INTEGER DEFAULT 0,
                status TEXT NOT NULL,
                error TEXT,
                created_at REAL NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_downloads_created_at ON downloads(created_at);
            CREATE INDEX IF NOT EXISTS idx_downloads_platform ON downloads(platform);
            CREATE INDEX IF NOT EXISTS idx_downloads_user_time ON downloads(user_id, created_at);
            """
        )
        # Auto-migrate existing databases created before quota columns existed
        cur = await self._conn.execute("PRAGMA table_info(users)")
        cols = {str(r["name"]) for r in await cur.fetchall()}
        if "daily_video_limit" not in cols:
            await self._conn.execute(
                "ALTER TABLE users ADD COLUMN daily_video_limit INTEGER DEFAULT NULL"
            )
        if "daily_mb_limit" not in cols:
            await self._conn.execute(
                "ALTER TABLE users ADD COLUMN daily_mb_limit INTEGER DEFAULT NULL"
            )
        cur = await self._conn.execute("PRAGMA table_info(downloads)")
        dl_cols = {str(r["name"]) for r in await cur.fetchall()}
        if "title" not in dl_cols:
            await self._conn.execute(
                "ALTER TABLE downloads ADD COLUMN title TEXT DEFAULT ''"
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

    async def upsert_user(
        self,
        user_id: int,
        username: Optional[str],
        first_name: Optional[str],
    ) -> str:
        now = time.time()
        await self.conn.execute(
            """
            INSERT INTO users (user_id, username, first_name, language, created_at, last_seen)
            VALUES (?, ?, ?, 'ar', ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                username = excluded.username,
                first_name = excluded.first_name,
                last_seen = excluded.last_seen
            """,
            (user_id, username or "", first_name or "", now, now),
        )
        await self.conn.commit()
        return await self.get_user_language(user_id)

    async def get_user_language(self, user_id: int) -> str:
        cursor = await self.conn.execute(
            "SELECT language FROM users WHERE user_id = ?", (user_id,)
        )
        row = await cursor.fetchone()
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

    async def log_download(
        self,
        user_id: int,
        platform: str,
        url: str,
        media_type: str,
        status: str,
        title: str = "",
        quality: str = "",
        file_size_bytes: int = 0,
        error: str = "",
    ) -> None:
        await self.conn.execute(
            """
            INSERT INTO downloads
                (user_id, platform, title, url, media_type, quality, file_size_bytes, status, error, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                platform,
                title[:250],
                url[:1000],
                media_type,
                quality,
                file_size_bytes,
                status,
                error[:500],
                time.time(),
            ),
        )
        await self.conn.commit()

    async def get_all_user_ids(self) -> List[int]:
        cursor = await self.conn.execute("SELECT user_id FROM users")
        rows = await cursor.fetchall()
        return [int(row["user_id"]) for row in rows]

    async def get_stats(self) -> StatsSnapshot:
        day_ago = time.time() - 86400

        cur = await self.conn.execute("SELECT COUNT(*) AS c FROM users")
        total_users = int((await cur.fetchone())["c"])

        cur = await self.conn.execute(
            "SELECT COUNT(*) AS c FROM users WHERE created_at >= ?", (day_ago,)
        )
        users_24h = int((await cur.fetchone())["c"])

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
            total_downloads=total_downloads,
            downloads_24h=downloads_24h,
            failed_downloads=failed_downloads,
            by_platform=by_platform,
        )

    async def get_users_download_summary(
        self, limit: int = 20, offset: int = 0, search: str = ""
    ) -> tuple[List[UserDownloadSummary], int]:
        cleaned = search.strip()
        where_sql = ""
        params: list[object] = []
        if cleaned:
            like = f"%{cleaned}%"
            where_sql = (
                "WHERE u.first_name LIKE ? OR u.username LIKE ? OR CAST(u.user_id AS TEXT) LIKE ?"
            )
            params.extend([like, like, like])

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
                COALESCE(SUM(CASE WHEN d.status = 'success' THEN 1 ELSE 0 END), 0) AS success_count,
                COALESCE(SUM(CASE WHEN d.status = 'failed' THEN 1 ELSE 0 END), 0) AS failed_count,
                COALESCE(SUM(CASE WHEN d.status = 'success' THEN d.file_size_bytes ELSE 0 END), 0) AS total_bytes
            FROM users u
            LEFT JOIN downloads d ON d.user_id = u.user_id
            {where_sql}
            GROUP BY u.user_id
            ORDER BY success_count DESC, u.last_seen DESC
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
            SELECT platform, title, media_type, quality, file_size_bytes, status, url, created_at
            FROM downloads
            WHERE user_id = ?
            ORDER BY created_at DESC
            LIMIT 5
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
        limit: int = 10,
        offset: int = 0,
    ) -> tuple[List[DownloadHistoryItem], int]:
        if user_id is not None:
            cur = await self.conn.execute(
                "SELECT COUNT(*) AS c FROM downloads WHERE user_id = ?", (user_id,)
            )
            total = int((await cur.fetchone())["c"])
            cur = await self.conn.execute(
                """
                SELECT
                    d.id, d.user_id, u.first_name, u.username,
                    d.platform, d.title, d.url, d.media_type,
                    d.quality, d.file_size_bytes, d.status, d.created_at
                FROM downloads d
                LEFT JOIN users u ON u.user_id = d.user_id
                WHERE d.user_id = ?
                ORDER BY d.created_at DESC
                LIMIT ? OFFSET ?
                """,
                (user_id, limit, offset),
            )
        else:
            cur = await self.conn.execute("SELECT COUNT(*) AS c FROM downloads")
            total = int((await cur.fetchone())["c"])
            cur = await self.conn.execute(
                """
                SELECT
                    d.id, d.user_id, u.first_name, u.username,
                    d.platform, d.title, d.url, d.media_type,
                    d.quality, d.file_size_bytes, d.status, d.created_at
                FROM downloads d
                LEFT JOIN users u ON u.user_id = d.user_id
                ORDER BY d.created_at DESC
                LIMIT ? OFFSET ?
                """,
                (limit, offset),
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
                url=str(r["url"]),
                media_type=str(r["media_type"]),
                quality=str(r["quality"] or ""),
                file_size_bytes=int(r["file_size_bytes"] or 0),
                status=str(r["status"]),
                created_at=float(r["created_at"]),
            )
            for r in rows
        ]
        return items, total

    # ------------------------------------------------------------------
    # Bot Pause / Maintenance State & Quotas
    # ------------------------------------------------------------------

    async def is_bot_paused(self) -> bool:
        cur = await self.conn.execute(
            "SELECT value FROM bot_settings WHERE key = 'bot_paused'"
        )
        row = await cur.fetchone()
        return bool(row and str(row["value"]).lower() in ("1", "true", "yes"))

    async def set_bot_paused(self, paused: bool) -> None:
        await self.conn.execute(
            "INSERT INTO bot_settings (key, value) VALUES ('bot_paused', ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            ("1" if paused else "0",),
        )
        await self.conn.commit()

    async def get_default_quotas(self) -> tuple[int, int]:
        cur = await self.conn.execute(
            "SELECT key, value FROM bot_settings WHERE key IN ('default_daily_video_limit', 'default_daily_mb_limit')"
        )
        rows = {str(r["key"]): str(r["value"]) for r in await cur.fetchall()}
        vid = int(rows.get("default_daily_video_limit", self._env_default_video_limit))
        mb = int(rows.get("default_daily_mb_limit", self._env_default_mb_limit))
        return max(0, vid), max(0, mb)

    async def set_default_quotas(self, video_limit: int, mb_limit: int) -> None:
        vid = max(0, int(video_limit))
        mb = max(0, int(mb_limit))
        await self.conn.execute(
            "INSERT INTO bot_settings (key, value) VALUES ('default_daily_video_limit', ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (str(vid),),
        )
        await self.conn.execute(
            "INSERT INTO bot_settings (key, value) VALUES ('default_daily_mb_limit', ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (str(mb),),
        )
        await self.conn.commit()

    async def set_user_quota(
        self,
        user_id: int,
        video_limit: Optional[int],
        mb_limit: Optional[int],
    ) -> None:
        now = time.time()
        vid = None if video_limit is None else max(0, int(video_limit))
        mb = None if mb_limit is None else max(0, int(mb_limit))
        await self.conn.execute(
            """
            INSERT INTO users (user_id, username, first_name, language, daily_video_limit, daily_mb_limit, created_at, last_seen)
            VALUES (?, '', '', 'ar', ?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                daily_video_limit = excluded.daily_video_limit,
                daily_mb_limit = excluded.daily_mb_limit
            """,
            (user_id, vid, mb, now, now),
        )
        await self.conn.commit()

    async def get_user_quota_status(self, user_id: int) -> UserQuotaStatus:
        default_vid, default_mb = await self.get_default_quotas()
        cur = await self.conn.execute(
            "SELECT daily_video_limit, daily_mb_limit FROM users WHERE user_id = ?",
            (user_id,),
        )
        row = await cur.fetchone()
        custom_vid = row["daily_video_limit"] if row else None
        custom_mb = row["daily_mb_limit"] if row else None

        is_custom = custom_vid is not None or custom_mb is not None
        eff_vid = int(custom_vid) if custom_vid is not None else default_vid
        eff_mb = int(custom_mb) if custom_mb is not None else default_mb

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
            used_videos_24h=int(usage["cnt"]),
            used_bytes_24h=int(usage["total_bytes"]),
            is_custom=is_custom,
        )
