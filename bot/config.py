from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent


def _parse_int_set(raw: str) -> set[int]:
    result: set[int] = set()
    for part in raw.split(","):
        cleaned = part.strip()
        if not cleaned:
            continue
        try:
            result.add(int(cleaned))
        except ValueError:
            pass
    return result


@dataclass(frozen=True)
class Settings:
    bot_token: str
    api_id: Optional[int] = None
    api_hash: Optional[str] = None
    bot_name: str = "Ali Tube"
    admin_ids: set[int] = field(default_factory=set)
    max_concurrent_downloads: int = 3
    user_rate_limit_count: int = 5
    user_rate_limit_window_seconds: int = 60
    default_daily_video_limit: int = 0
    default_daily_mb_limit: int = 0
    max_file_size_mb: int = 1950
    max_carousel_items: int = 10
    download_dir: Path = BASE_DIR / "downloads"
    data_dir: Path = BASE_DIR / "data"
    cookies_dir: Path = BASE_DIR / "cookies"
    db_path: Path = BASE_DIR / "data" / "ali_tube.db"
    session_path: Path = BASE_DIR / "data" / "ali_tube_bot"
    ffmpeg_location: Optional[str] = None
    proxy_url: Optional[str] = None
    log_level: str = "INFO"
    admin_api_enabled: bool = True
    admin_api_host: str = "0.0.0.0"
    admin_api_port: int = 8080
    admin_api_key: str = ""
    cloudflare_tunnel_token: str = ""
    web_panel_dir: Path = BASE_DIR / "web_panel"

    @property
    def use_mtproto(self) -> bool:
        return bool(self.api_id and self.api_hash)

    @property
    def effective_max_file_size_mb(self) -> int:
        if self.use_mtproto:
            return min(2000, self.max_file_size_mb)
        return min(49, self.max_file_size_mb)

    @property
    def max_limit_label(self) -> str:
        return "2GB" if self.use_mtproto else "50MB"

    def ensure_dirs(self) -> None:
        self.download_dir.mkdir(parents=True, exist_ok=True)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.cookies_dir.mkdir(parents=True, exist_ok=True)

    def get_cookie_file(self, platform: str) -> Optional[Path]:
        """Return platform-specific cookies.txt if present and non-empty, else global cookies.txt."""
        candidates = [
            self.cookies_dir / f"{platform}.txt",
            self.cookies_dir / f"{platform}_cookies.txt",
            self.cookies_dir / "cookies.txt",
        ]
        for candidate in candidates:
            if candidate.is_file() and candidate.stat().st_size > 0:
                return candidate
        return None


def load_settings(env_path: Optional[Path] = None) -> Settings:
    load_dotenv(dotenv_path=env_path or (BASE_DIR / ".env"), override=True)

    bot_token = os.getenv("BOT_TOKEN", "").strip()
    if not bot_token or "YOUR_BOT_TOKEN_HERE" in bot_token:
        raise ValueError("Missing required environment variable in .env: BOT_TOKEN")

    api_id_raw = os.getenv("API_ID", "").strip()
    api_hash_raw = os.getenv("API_HASH", "").strip()

    api_id: Optional[int] = None
    api_hash: Optional[str] = None

    if api_id_raw and api_hash_raw and "your_api_hash_here" not in api_hash_raw:
        try:
            parsed_id = int(api_id_raw)
            if parsed_id > 0:
                api_id = parsed_id
                api_hash = api_hash_raw
        except ValueError as exc:
            raise ValueError("API_ID must be a valid integer from my.telegram.org") from exc

    data_dir = Path(os.getenv("DATA_DIR", str(BASE_DIR / "data"))).resolve()
    download_dir = Path(os.getenv("DOWNLOAD_DIR", str(BASE_DIR / "downloads"))).resolve()
    cookies_dir = Path(os.getenv("COOKIES_DIR", str(BASE_DIR / "cookies"))).resolve()

    settings = Settings(
        bot_token=bot_token,
        api_id=api_id,
        api_hash=api_hash,
        bot_name=os.getenv("BOT_NAME", "Ali Tube").strip() or "Ali Tube",
        admin_ids=_parse_int_set(os.getenv("ADMIN_IDS", "")),
        max_concurrent_downloads=max(1, int(os.getenv("MAX_CONCURRENT_DOWNLOADS", "3"))),
        user_rate_limit_count=max(1, int(os.getenv("USER_RATE_LIMIT_COUNT", "5"))),
        user_rate_limit_window_seconds=max(
            5, int(os.getenv("USER_RATE_LIMIT_WINDOW_SECONDS", "60"))
        ),
        default_daily_video_limit=max(0, int(os.getenv("DEFAULT_DAILY_VIDEO_LIMIT", "0"))),
        default_daily_mb_limit=max(0, int(os.getenv("DEFAULT_DAILY_MB_LIMIT", "0"))),
        max_file_size_mb=min(2000, max(10, int(os.getenv("MAX_FILE_SIZE_MB", "1950")))),
        max_carousel_items=min(10, max(1, int(os.getenv("MAX_CAROUSEL_ITEMS", "10")))),
        download_dir=download_dir,
        data_dir=data_dir,
        cookies_dir=cookies_dir,
        db_path=data_dir / "ali_tube.db",
        session_path=data_dir / "ali_tube_bot",
        ffmpeg_location=os.getenv("FFMPEG_LOCATION", "").strip() or None,
        proxy_url=os.getenv("PROXY_URL", "").strip() or None,
        log_level=os.getenv("LOG_LEVEL", "INFO").strip().upper(),
        admin_api_enabled=os.getenv("ADMIN_API_ENABLED", "true").strip().lower()
        in ("1", "true", "yes", "on"),
        admin_api_host=os.getenv("ADMIN_API_HOST", "0.0.0.0").strip() or "0.0.0.0",
        admin_api_port=int(os.getenv("ADMIN_API_PORT", "8080")),
        admin_api_key=os.getenv("ADMIN_API_KEY", "").strip(),
        cloudflare_tunnel_token=os.getenv("CLOUDFLARE_TUNNEL_TOKEN", "").strip(),
        web_panel_dir=Path(
            os.getenv("WEB_PANEL_DIR", str(BASE_DIR / "web_panel"))
        ).resolve(),
    )
    settings.ensure_dirs()
    return settings
