from __future__ import annotations

import asyncio
import html
import json
import logging
import re
import shutil
import subprocess
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, List, Optional
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup
from PIL import Image
from yt_dlp import YoutubeDL
from yt_dlp.utils import DownloadError

from bot.config import Settings
from bot.rate_limiter import JobCancelledError
from bot.services.platform import Platform
from bot.services.progress import format_size

logger = logging.getLogger(__name__)

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9,ar;q=0.8",
}

VIDEO_EXTENSIONS = {".mp4", ".mkv", ".webm", ".mov", ".m4v"}
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
AUDIO_EXTENSIONS = {".mp3", ".m4a", ".ogg", ".opus"}


@dataclass
class QualityOption:
    code: str          # e.g. "v1080", "v720", "mp3"
    label: str         # e.g. "🎬 1080p (~45.2 MB)"
    height: Optional[int] = None
    is_audio: bool = False
    approx_bytes: Optional[int] = None


@dataclass
class MediaInfo:
    platform: Platform
    url: str
    title: str
    uploader: str = ""
    duration: Optional[float] = None
    qualities: List[QualityOption] = field(default_factory=list)
    min_video_mb: Optional[float] = None
    audio_fits: bool = True


@dataclass
class DownloadedItem:
    path: Path
    media_type: str  # "video", "photo", "audio"
    width: int = 0
    height: int = 0
    duration: int = 0
    thumb_path: Optional[Path] = None
    title: str = ""
    performer: str = ""


@dataclass
class DownloadResult:
    platform: Platform
    title: str
    items: List[DownloadedItem]
    work_dir: Path
    quality_label: str = "best"
    channel: str = ""

    @property
    def total_size_bytes(self) -> int:
        return sum(item.path.stat().st_size for item in self.items if item.path.exists())

    def cleanup(self) -> None:
        shutil.rmtree(self.work_dir, ignore_errors=True)


ProgressHook = Callable[[int, int], None]


class MediaDownloader:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.ffmpeg_bin = self._resolve_binary("ffmpeg")
        self.ffprobe_bin = self._resolve_binary("ffprobe")
        self.node_bin = shutil.which("node")

    def _resolve_binary(self, name: str) -> Optional[str]:
        if self.settings.ffmpeg_location:
            loc = Path(self.settings.ffmpeg_location)
            if loc.is_dir():
                for candidate in (loc / name, loc / f"{name}.exe"):
                    if candidate.exists():
                        return str(candidate)
            elif loc.is_file() and name == "ffmpeg":
                return str(loc)
            elif loc.is_file() and name == "ffprobe":
                sibling = loc.parent / ("ffprobe.exe" if loc.suffix == ".exe" else "ffprobe")
                if sibling.exists():
                    return str(sibling)
        return shutil.which(name)

    def _base_ydl_opts(self, platform: Platform) -> dict[str, Any]:
        opts: dict[str, Any] = {
            "quiet": True,
            "no_warnings": True,
            "nocolor": True,
            "retries": 3,
            "fragment_retries": 3,
            "socket_timeout": 30,
            "concurrent_fragment_downloads": 4,
            "http_headers": DEFAULT_HEADERS,
            "geo_bypass": True,
        }
        cookie_file = self.settings.get_cookie_file(platform.value)
        if cookie_file:
            opts["cookiefile"] = str(cookie_file)
        if self.settings.ffmpeg_location:
            opts["ffmpeg_location"] = self.settings.ffmpeg_location
        elif self.ffmpeg_bin:
            opts["ffmpeg_location"] = str(Path(self.ffmpeg_bin).parent)
        if self.node_bin:
            opts["js_runtimes"] = {"node": {"path": self.node_bin}}
        if self.settings.proxy_url:
            opts["proxy"] = self.settings.proxy_url
        return opts

    @staticmethod
    def check_blocked_keywords(
        text_parts: list[str], blocked_keywords: Optional[list[str]]
    ) -> Optional[str]:
        if not blocked_keywords:
            return None
        haystack = " ".join(p for p in text_parts if p).lower()
        for kw in blocked_keywords:
            clean = kw.strip().lower()
            if clean and clean in haystack:
                return clean
        return None

    def _effective_max_mb(self, override_mb: Optional[int] = None) -> int:
        base = self.settings.effective_max_file_size_mb
        if override_mb and override_mb > 0:
            return min(base, int(override_mb))
        return base

    # ------------------------------------------------------------------
    # Public async API
    # ------------------------------------------------------------------

    async def inspect_youtube(
        self,
        url: str,
        max_file_mb: Optional[int] = None,
        max_duration_min: Optional[int] = None,
        max_resolution: Optional[int] = None,
        blocked_keywords: Optional[list[str]] = None,
    ) -> MediaInfo:
        """Fetch YouTube video metadata and build available quality options."""
        return await asyncio.to_thread(
            self._inspect_youtube_sync,
            url,
            max_file_mb,
            max_duration_min,
            max_resolution,
            blocked_keywords,
        )

    async def download_youtube(
        self,
        url: str,
        quality_code: str,
        progress_cb: Optional[ProgressHook] = None,
        max_file_mb: Optional[int] = None,
        max_duration_min: Optional[int] = None,
        max_resolution: Optional[int] = None,
        blocked_keywords: Optional[list[str]] = None,
        cancel_check: Optional[Callable[[], bool]] = None,
    ) -> DownloadResult:
        """Download a YouTube video at selected resolution or extract MP3 audio."""
        work_dir = self._create_work_dir()
        try:
            return await asyncio.to_thread(
                self._download_youtube_sync,
                url,
                quality_code,
                work_dir,
                progress_cb,
                max_file_mb,
                max_duration_min,
                max_resolution,
                blocked_keywords,
                cancel_check,
            )
        except Exception:
            shutil.rmtree(work_dir, ignore_errors=True)
            raise

    async def download_direct(
        self,
        platform: Platform,
        url: str,
        progress_cb: Optional[ProgressHook] = None,
        max_file_mb: Optional[int] = None,
        max_duration_min: Optional[int] = None,
        max_resolution: Optional[int] = None,
        blocked_keywords: Optional[list[str]] = None,
        cancel_check: Optional[Callable[[], bool]] = None,
    ) -> DownloadResult:
        """Auto-download best quality video/carousel for TikTok, Instagram, Threads, Snapchat."""
        hit = self.check_blocked_keywords([url], blocked_keywords)
        if hit:
            raise ValueError(f"CONTENT_BLOCKED:{hit}")

        work_dir = self._create_work_dir()
        try:
            result = await self._download_direct_with_fallbacks(
                platform,
                url,
                work_dir,
                progress_cb,
                max_file_mb=max_file_mb,
                max_duration_min=max_duration_min,
                max_resolution=max_resolution,
                blocked_keywords=blocked_keywords,
                cancel_check=cancel_check,
            )
            hit = self.check_blocked_keywords(
                [url, result.title, result.channel], blocked_keywords
            )
            if hit:
                result.cleanup()
                raise ValueError(f"CONTENT_BLOCKED:{hit}")
            if max_duration_min and max_duration_min > 0:
                for it in result.items:
                    if it.duration > max_duration_min * 60:
                        result.cleanup()
                        raise ValueError(
                            f"DURATION_TOO_LONG:{it.duration / 60:.1f}:{max_duration_min}"
                        )
            return result
        except Exception:
            shutil.rmtree(work_dir, ignore_errors=True)
            raise

    # ------------------------------------------------------------------
    # YouTube inspection & download
    # ------------------------------------------------------------------

    @staticmethod
    def _format_resolution(fmt: dict[str, Any]) -> Optional[int]:
        """Return standard resolution (short side) for both landscape and vertical (Shorts) videos."""
        w = fmt.get("width")
        h = fmt.get("height")
        if w and h:
            return int(min(w, h))
        if h:
            return int(h)
        if w:
            return int(w)
        return None

    @staticmethod
    def _video_codec_rank(fmt: dict[str, Any]) -> int:
        """Prefer H.264 (avc1) for universal mobile Telegram playback, then VP9, then others."""
        vcodec = str(fmt.get("vcodec") or "").lower()
        ext = str(fmt.get("ext") or "").lower()
        proto = str(fmt.get("protocol") or "").lower()
        is_direct = 1 if proto in ("https", "http") else 0
        if vcodec.startswith("avc1") or vcodec.startswith("h264"):
            return 30 + is_direct * 2 + (1 if ext == "mp4" else 0)
        if vcodec.startswith("vp9") or vcodec.startswith("vp09"):
            return 20 + is_direct * 2
        if vcodec.startswith("av01"):
            return 10 + is_direct * 2
        return 5 + is_direct

    def _select_best_video_formats_by_res(
        self,
        formats: list[dict[str, Any]],
        duration: Optional[float],
        best_audio_size: int,
        max_bytes: int,
    ) -> dict[int, tuple[dict[str, Any], int]]:
        target_resolutions = [2160, 1440, 1080, 720, 480, 360, 240, 144]
        picked: dict[int, tuple[dict[str, Any], int, int]] = {}

        for fmt in formats:
            if fmt.get("vcodec") in (None, "none"):
                continue
            res = self._format_resolution(fmt)
            if not res:
                continue
            matched = next((tr for tr in target_resolutions if abs(res - tr) <= 45), None)
            if matched is None:
                continue

            sz = self._estimate_format_size(fmt, duration) or 0
            if fmt.get("acodec") in (None, "none") and best_audio_size:
                sz += best_audio_size
            if sz > max_bytes:
                continue

            rank = self._video_codec_rank(fmt)
            prev = picked.get(matched)
            if prev is None or rank > prev[2] or (rank == prev[2] and sz > 0 and (prev[1] == 0 or sz < prev[1])):
                picked[matched] = (fmt, sz, rank)

        return {k: (v[0], v[1]) for k, v in picked.items()}

    def _inspect_youtube_sync(
        self,
        url: str,
        max_file_mb: Optional[int] = None,
        max_duration_min: Optional[int] = None,
        max_resolution: Optional[int] = None,
        blocked_keywords: Optional[list[str]] = None,
    ) -> MediaInfo:
        hit = self.check_blocked_keywords([url], blocked_keywords)
        if hit:
            raise ValueError(f"CONTENT_BLOCKED:{hit}")

        opts = self._base_ydl_opts(Platform.YOUTUBE)
        opts["noplaylist"] = True
        opts["skip_download"] = True
        opts["ignore_no_formats_error"] = True

        with YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
            if not info:
                raise RuntimeError("Could not extract video information.")

        if info.get("_type") == "playlist" and info.get("entries"):
            info = next((e for e in info["entries"] if e), info)

        title = (info.get("title") or "YouTube Video").strip()
        uploader = (info.get("uploader") or info.get("channel") or "").strip()
        duration = info.get("duration")

        hit = self.check_blocked_keywords([url, title, uploader], blocked_keywords)
        if hit:
            raise ValueError(f"CONTENT_BLOCKED:{hit}")

        if max_duration_min and max_duration_min > 0 and duration:
            if float(duration) > max_duration_min * 60:
                raise ValueError(
                    f"DURATION_TOO_LONG:{float(duration) / 60:.1f}:{max_duration_min}"
                )

        formats = info.get("formats") or []

        audio_sizes: list[int] = []
        for fmt in formats:
            if fmt.get("vcodec") == "none" and fmt.get("acodec") not in (None, "none"):
                sz = self._estimate_format_size(fmt, duration)
                if sz and sz > 0:
                    audio_sizes.append(sz)

        best_audio_size = max(audio_sizes) if audio_sizes else 0
        min_audio_size = min(audio_sizes) if audio_sizes else 0

        eff_max_mb = self._effective_max_mb(max_file_mb)
        max_bytes = eff_max_mb * 1024 * 1024
        picked = self._select_best_video_formats_by_res(
            formats, duration, best_audio_size, max_bytes
        )

        qualities: List[QualityOption] = []
        for res in [2160, 1440, 1080, 720, 480, 360, 240, 144]:
            if res not in picked:
                continue
            if max_resolution and max_resolution > 0 and res > max_resolution:
                continue
            _, est = picked[res]
            size_hint = f" (~{format_size(est)})" if est > 0 else ""
            qualities.append(
                QualityOption(
                    code=f"v{res}",
                    label=f"🎬 {res}p{size_hint}",
                    height=res,
                    is_audio=False,
                    approx_bytes=est or None,
                )
            )

        min_video_mb: Optional[float] = None
        if not qualities:
            video_sizes: list[int] = []
            for fmt in formats:
                if fmt.get("vcodec") in (None, "none"):
                    continue
                sz = self._estimate_format_size(fmt, duration) or 0
                if sz > 0:
                    total_sz = sz + (min_audio_size if fmt.get("acodec") in (None, "none") else 0)
                    video_sizes.append(total_sz)
            if video_sizes:
                min_video_mb = min(video_sizes) / (1024 * 1024)
            else:
                qualities.append(
                    QualityOption(code="vbest", label="🎬 Best Available", is_audio=False)
                )

        est_mp3_bytes = int(float(duration) * 192 * 1000 / 8) if duration else min_audio_size
        audio_fits = est_mp3_bytes <= max_bytes if est_mp3_bytes > 0 else True

        return MediaInfo(
            platform=Platform.YOUTUBE,
            url=url,
            title=title,
            uploader=uploader,
            duration=duration,
            qualities=qualities,
            min_video_mb=min_video_mb,
            audio_fits=audio_fits,
        )

    def _download_youtube_sync(
        self,
        url: str,
        quality_code: str,
        work_dir: Path,
        progress_cb: Optional[ProgressHook],
        max_file_mb: Optional[int] = None,
        max_duration_min: Optional[int] = None,
        max_resolution: Optional[int] = None,
        blocked_keywords: Optional[list[str]] = None,
        cancel_check: Optional[Callable[[], bool]] = None,
    ) -> DownloadResult:
        if cancel_check and cancel_check():
            raise JobCancelledError("Cancelled before download")

        opts = self._base_ydl_opts(Platform.YOUTUBE)
        opts["noplaylist"] = True
        opts["outtmpl"] = str(work_dir / "%(id)s.%(ext)s")
        opts["writethumbnail"] = True

        eff_max_mb = self._effective_max_mb(max_file_mb)
        max_bytes = eff_max_mb * 1024 * 1024
        opts["progress_hooks"] = [
            self._make_ydl_progress_hook(
                progress_cb, max_bytes=max_bytes, cancel_check=cancel_check
            )
        ]

        is_audio = quality_code == "mp3"
        if is_audio:
            opts["format"] = "bestaudio[ext=m4a]/bestaudio/best"
            opts["postprocessors"] = [
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "mp3",
                    "preferredquality": "192",
                },
                {"key": "FFmpegMetadata"},
            ]
            quality_label = "MP3"
        else:
            chosen_format_str = (
                "bestvideo[vcodec^=avc1][ext=mp4]+bestaudio[ext=m4a]/"
                "bestvideo[ext=mp4]+bestaudio[ext=m4a]/"
                "bestvideo+bestaudio/best"
            )
            quality_label = "best"

            if quality_code.startswith("v") and quality_code[1:].isdigit():
                target_res = int(quality_code[1:])
                if max_resolution and max_resolution > 0:
                    target_res = min(target_res, max_resolution)
                quality_label = f"{target_res}p"
                probe_opts = self._base_ydl_opts(Platform.YOUTUBE)
                probe_opts["noplaylist"] = True
                probe_opts["skip_download"] = True
                probe_opts["ignore_no_formats_error"] = True
                with YoutubeDL(probe_opts) as probe_ydl:
                    probe_info = probe_ydl.extract_info(url, download=False) or {}
                formats = probe_info.get("formats") or []
                duration = probe_info.get("duration")
                best_audio_size = 0
                for f in formats:
                    if f.get("vcodec") == "none" and f.get("acodec") not in (None, "none"):
                        sz = self._estimate_format_size(f, duration) or 0
                        if sz > best_audio_size:
                            best_audio_size = sz
                picked = self._select_best_video_formats_by_res(
                    formats, duration, best_audio_size, max_bytes
                )
                matched_entry = picked.get(target_res)
                if not matched_entry and picked:
                    lower = [r for r in picked if r <= target_res]
                    fallback_res = max(lower) if lower else min(picked)
                    matched_entry = picked[fallback_res]
                if matched_entry:
                    fmt = matched_entry[0]
                    fmt_id = str(fmt["format_id"])
                    if fmt.get("acodec") in (None, "none"):
                        chosen_format_str = (
                            f"{fmt_id}+bestaudio[ext=m4a]/"
                            f"{fmt_id}+bestaudio/"
                            f"{fmt_id}/bestvideo+bestaudio/best"
                        )
                    else:
                        chosen_format_str = f"{fmt_id}/bestvideo+bestaudio/best"
                else:
                    chosen_format_str = (
                        f"bestvideo[height<={target_res}]+bestaudio/"
                        f"bestvideo[width<={target_res}]+bestaudio/"
                        "bestvideo+bestaudio/best"
                    )

            opts["format"] = chosen_format_str
            opts["merge_output_format"] = "mp4"
            opts["postprocessor_args"] = {"Merger": ["-movflags", "+faststart"]}

        with YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
            if not info:
                raise RuntimeError("Download returned no metadata.")

        title = (info.get("title") or "YouTube").strip()
        uploader = (info.get("uploader") or info.get("channel") or "").strip()
        duration = int(info.get("duration") or 0)

        items = self._collect_items_from_dir(
            work_dir,
            expect_audio=is_audio,
            default_title=title,
            default_performer=uploader,
            default_duration=duration,
        )
        if not items:
            raise RuntimeError("No output file produced after download.")

        return DownloadResult(
            platform=Platform.YOUTUBE,
            title=title,
            channel=uploader,
            items=items,
            work_dir=work_dir,
            quality_label=quality_label,
        )

    # ------------------------------------------------------------------
    # Direct platforms (TikTok, Instagram, Threads, Snapchat) + Fallbacks
    # ------------------------------------------------------------------

    async def _download_direct_with_fallbacks(
        self,
        platform: Platform,
        url: str,
        work_dir: Path,
        progress_cb: Optional[ProgressHook],
        max_file_mb: Optional[int] = None,
        max_duration_min: Optional[int] = None,
        max_resolution: Optional[int] = None,
        blocked_keywords: Optional[list[str]] = None,
        cancel_check: Optional[Callable[[], bool]] = None,
    ) -> DownloadResult:
        primary_error: Optional[Exception] = None

        if platform == Platform.THREADS:
            try:
                return await self._download_threads_fallback(url, work_dir, progress_cb)
            except Exception as exc:
                logger.info("Threads primary extractor failed, trying yt-dlp: %s", exc)
                primary_error = exc

        try:
            result = await asyncio.to_thread(
                self._download_generic_ydl_sync,
                platform,
                url,
                work_dir,
                progress_cb,
                max_file_mb,
                max_resolution,
                cancel_check,
            )
            if result.items:
                return result
        except (ValueError, JobCancelledError):
            raise
        except Exception as exc:
            logger.info("yt-dlp failed for %s (%s): %s", platform.value, url, exc)
            primary_error = exc

        if platform == Platform.TIKTOK:
            try:
                return await self._download_tiktok_fallback(url, work_dir, progress_cb)
            except Exception as exc:
                logger.warning("TikTok fallback failed: %s", exc)
                primary_error = exc

        elif platform == Platform.INSTAGRAM:
            try:
                return await self._download_instagram_fallback(url, work_dir, progress_cb)
            except Exception as exc:
                logger.warning("Instagram fallback failed: %s", exc)
                primary_error = exc

        elif platform == Platform.SNAPCHAT:
            try:
                return await self._download_snapchat_fallback(url, work_dir, progress_cb)
            except Exception as exc:
                logger.warning("Snapchat fallback failed: %s", exc)
                primary_error = exc

        raise RuntimeError(str(primary_error or "Could not extract media from link."))

    def _download_generic_ydl_sync(
        self,
        platform: Platform,
        url: str,
        work_dir: Path,
        progress_cb: Optional[ProgressHook],
        max_file_mb: Optional[int] = None,
        max_resolution: Optional[int] = None,
        cancel_check: Optional[Callable[[], bool]] = None,
    ) -> DownloadResult:
        opts = self._base_ydl_opts(platform)
        opts["outtmpl"] = str(work_dir / "%(autonumber)02d_%(id)s.%(ext)s")
        if max_resolution and max_resolution > 0:
            opts["format"] = (
                f"bestvideo[height<={max_resolution}][ext=mp4]+bestaudio[ext=m4a]/"
                f"best[height<={max_resolution}][ext=mp4]/"
                "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best"
            )
        else:
            opts["format"] = (
                "bestvideo[ext=mp4]+bestaudio[ext=m4a]/"
                "best[ext=mp4]/bestvideo+bestaudio/best"
            )
        opts["merge_output_format"] = "mp4"
        opts["playlistend"] = self.settings.max_carousel_items
        opts["writethumbnail"] = True
        opts["postprocessor_args"] = {"Merger": ["-movflags", "+faststart"]}

        max_bytes = self._effective_max_mb(max_file_mb) * 1024 * 1024
        opts["progress_hooks"] = [
            self._make_ydl_progress_hook(
                progress_cb, max_bytes=max_bytes, cancel_check=cancel_check
            )
        ]

        with YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
            if not info:
                raise DownloadError("No media information returned.")

        title = (
            info.get("title")
            or info.get("description")
            or platform.display_name
        )
        title = str(title).strip().splitlines()[0][:160]
        uploader = str(
            info.get("uploader") or info.get("channel") or info.get("creator") or ""
        ).strip()

        items = self._collect_items_from_dir(
            work_dir,
            expect_audio=False,
            default_title=title,
            default_performer=uploader,
        )
        if not items:
            raise DownloadError("No downloadable media files found.")

        return DownloadResult(
            platform=platform,
            title=title,
            channel=uploader,
            items=items[: self.settings.max_carousel_items],
            work_dir=work_dir,
            quality_label="best",
        )

    # ---- TikTok Fallback (handles photo slideshows & watermark-free video) ----

    async def _download_tiktok_fallback(
        self,
        url: str,
        work_dir: Path,
        progress_cb: Optional[ProgressHook],
    ) -> DownloadResult:
        async with httpx.AsyncClient(
            headers=DEFAULT_HEADERS, follow_redirects=True, timeout=30.0
        ) as client:
            resp = await client.post(
                "https://www.tikwm.com/api/",
                data={"url": url, "hd": 1},
            )
            resp.raise_for_status()
            payload = resp.json()

        data = payload.get("data") or {}
        if payload.get("code") != 0 or not data:
            raise RuntimeError(payload.get("msg") or "TikTok API returned no data.")

        title = (data.get("title") or "TikTok").strip()[:160]
        author_obj = data.get("author") or {}
        channel = str(author_obj.get("nickname") or author_obj.get("unique_id") or "").strip()
        items: List[DownloadedItem] = []

        images = data.get("images") or []
        if images:
            image_paths: List[Path] = []
            for idx, img_url in enumerate(images[: self.settings.max_carousel_items], start=1):
                dest = work_dir / f"tiktok_{idx:02d}.jpg"
                await self._http_download_file(img_url, dest, progress_cb=None)
                image_paths.append(dest)

            music_url = data.get("music")
            if not music_url and isinstance(data.get("music_info"), dict):
                music_url = data["music_info"].get("play")

            merged_video: Optional[Path] = None
            if music_url and self.ffmpeg_bin and image_paths:
                try:
                    audio_path = work_dir / "tiktok_music.mp3"
                    await self._http_download_file(str(music_url), audio_path, progress_cb=None)
                    merged_video = await asyncio.to_thread(
                        self._render_slideshow_video_sync,
                        image_paths,
                        audio_path,
                        work_dir / "tiktok_slideshow.mp4",
                    )
                except Exception as exc:
                    logger.warning("TikTok slideshow ffmpeg merge failed, falling back to photos: %s", exc)
                    merged_video = None

            if merged_video and merged_video.exists() and merged_video.stat().st_size > 0:
                thumb = self._prepare_thumbnail(image_paths[0], work_dir / "tiktok_thumb.jpg")
                items.append(
                    self._build_video_item(
                        merged_video,
                        work_dir,
                        title,
                        existing_thumb=thumb,
                    )
                )
            else:
                for img_path in image_paths:
                    items.append(DownloadedItem(path=img_path, media_type="photo", title=title))
        else:
            video_url = data.get("hdplay") or data.get("play") or data.get("wmplay")
            if not video_url:
                raise RuntimeError("No TikTok video URL found.")
            dest = work_dir / "tiktok_video.mp4"
            await self._http_download_file(video_url, dest, progress_cb=progress_cb)
            items.append(self._build_video_item(dest, work_dir, title))

        return DownloadResult(
            platform=Platform.TIKTOK,
            title=title,
            channel=channel,
            items=items,
            work_dir=work_dir,
            quality_label="hd",
        )

    def _render_slideshow_video_sync(
        self,
        image_paths: List[Path],
        audio_path: Path,
        out_path: Path,
    ) -> Path:
        """Render 1 or more TikTok slideshow images + music track into a streamable H.264 MP4."""
        if not self.ffmpeg_bin:
            raise RuntimeError("ffmpeg binary not found")

        audio_dur = self._probe_duration(audio_path)
        if audio_dur <= 0:
            audio_dur = max(6, len(image_paths) * 3)
        # Keep reasonable cap in case audio track is unusually long
        audio_dur = min(audio_dur, 180)

        # Determine target even canvas dimensions from the first image (capped at 1080px)
        with Image.open(image_paths[0]) as im:
            iw, ih = im.size
        scale = min(1.0, 1080.0 / max(iw, ih, 1))
        tw = max(2, int(round(iw * scale)) // 2 * 2)
        th = max(2, int(round(ih * scale)) // 2 * 2)

        if len(image_paths) == 1:
            cmd = [
                self.ffmpeg_bin,
                "-y",
                "-loop",
                "1",
                "-framerate",
                "2",
                "-i",
                str(image_paths[0]),
                "-i",
                str(audio_path),
                "-vf",
                f"scale={tw}:{th}:force_original_aspect_ratio=decrease,pad={tw}:{th}:(ow-iw)/2:(oh-ih)/2:black,format=yuv420p",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-tune",
                "stillimage",
                "-crf",
                "23",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-t",
                str(audio_dur),
                "-shortest",
                "-movflags",
                "+faststart",
                str(out_path),
            ]
        else:
            # Normalize every slide to the same even JPEG dimensions so concat works reliably
            norm_paths: List[Path] = []
            for idx, img_p in enumerate(image_paths):
                norm_p = out_path.parent / f"slide_norm_{idx:02d}.jpg"
                with Image.open(img_p) as raw_im:
                    rgb = raw_im.convert("RGB")
                    rgb.thumbnail((tw, th))
                    canvas = Image.new("RGB", (tw, th), (0, 0, 0))
                    ox = (tw - rgb.width) // 2
                    oy = (th - rgb.height) // 2
                    canvas.paste(rgb, (ox, oy))
                    canvas.save(norm_p, format="JPEG", quality=92)
                norm_paths.append(norm_p)

            per_slide = max(2.5, audio_dur / len(norm_paths))
            concat_file = out_path.parent / "slides.txt"
            lines: List[str] = []
            for p in norm_paths:
                escaped = str(p).replace("\\", "/").replace("'", "'\\''")
                lines.append(f"file '{escaped}'")
                lines.append(f"duration {per_slide:.2f}")
            # FFmpeg concat demuxer requires repeating the last frame entry
            last_escaped = str(norm_paths[-1]).replace("\\", "/").replace("'", "'\\''")
            lines.append(f"file '{last_escaped}'")
            concat_file.write_text("\n".join(lines), encoding="utf-8")

            cmd = [
                self.ffmpeg_bin,
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(concat_file),
                "-i",
                str(audio_path),
                "-vf",
                "fps=25,format=yuv420p",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "23",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-t",
                str(audio_dur),
                "-shortest",
                "-movflags",
                "+faststart",
                str(out_path),
            ]

        proc = subprocess.run(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            timeout=120,
            check=False,
        )
        if proc.returncode != 0 or not out_path.exists():
            err = proc.stderr.decode("utf-8", errors="ignore")[-300:]
            raise RuntimeError(f"ffmpeg slideshow failed: {err}")
        return out_path

    # ---- Instagram Fallback (embed / meta / carousel photos & videos) ----

    async def _download_instagram_fallback(
        self,
        url: str,
        work_dir: Path,
        progress_cb: Optional[ProgressHook],
    ) -> DownloadResult:
        # Extract shortcode for /p/, /reel/, /tv/
        match = re.search(r"instagram\.com/(?:[^/]+/)?(?:p|reel|reels|tv)/([A-Za-z0-9_-]+)", url)
        media_urls: List[tuple[str, str]] = []  # (url, "video"|"photo")
        title = "Instagram"

        async with httpx.AsyncClient(
            headers=DEFAULT_HEADERS, follow_redirects=True, timeout=30.0
        ) as client:
            target = (
                f"https://www.instagram.com/p/{match.group(1)}/embed/captioned/"
                if match
                else url
            )
            resp = await client.get(target)
            html_text = resp.text

            # Try to extract JSON context embedded in Instagram embed HTML
            json_matches = re.findall(r'"video_url":"(https:[^"]+)"', html_text)
            for raw in json_matches:
                clean = raw.replace("\\u0026", "&").replace("\\/", "/")
                if (clean, "video") not in media_urls:
                    media_urls.append((clean, "video"))

            # If no video found, inspect carousel / display_url images
            if not media_urls:
                soup = BeautifulSoup(html_text, "html.parser")
                caption_el = soup.select_one(".Caption")
                if caption_el:
                    title = caption_el.get_text(" ", strip=True)[:160] or title

                # Look for edge_sidecar_to_children display_url or EmbeddedMediaImage
                display_urls = re.findall(r'"display_url":"(https:[^"]+)"', html_text)
                for raw in display_urls:
                    clean = raw.replace("\\u0026", "&").replace("\\/", "/")
                    if (clean, "photo") not in media_urls:
                        media_urls.append((clean, "photo"))

                if not media_urls:
                    for img in soup.select("img.EmbeddedMediaImage"):
                        src = img.get("src")
                        if src and (src, "photo") not in media_urls:
                            media_urls.append((src, "photo"))

        if not media_urls:
            raise RuntimeError(
                "Instagram post could not be fetched. Add cookies/instagram.txt for login-protected posts."
            )

        items: List[DownloadedItem] = []
        for idx, (m_url, m_type) in enumerate(
            media_urls[: self.settings.max_carousel_items], start=1
        ):
            ext = ".mp4" if m_type == "video" else ".jpg"
            dest = work_dir / f"ig_{idx:02d}{ext}"
            await self._http_download_file(
                m_url, dest, progress_cb=progress_cb if len(media_urls) == 1 else None
            )
            if m_type == "video":
                items.append(self._build_video_item(dest, work_dir, title))
            else:
                items.append(DownloadedItem(path=dest, media_type="photo", title=title))

        return DownloadResult(
            platform=Platform.INSTAGRAM,
            title=title,
            items=items,
            work_dir=work_dir,
        )

    # ---- Threads Extractor (supports threads.net & threads.com videos/photos/carousels) ----

    async def _download_threads_fallback(
        self,
        url: str,
        work_dir: Path,
        progress_cb: Optional[ProgressHook],
    ) -> DownloadResult:
        # Normalize threads.com -> threads.net or keep original
        headers = {
            **DEFAULT_HEADERS,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Sec-Fetch-Dest": "document",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "none",
        }

        async with httpx.AsyncClient(
            headers=headers, follow_redirects=True, timeout=30.0
        ) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            page_html = resp.text

        soup = BeautifulSoup(page_html, "html.parser")
        title = "Threads"
        og_desc = soup.find("meta", attrs={"property": "og:description"})
        if og_desc and og_desc.get("content"):
            title = html.unescape(str(og_desc["content"])).strip()[:160]

        media_entries: List[tuple[str, str]] = []  # (url, "video"|"photo")
        seen_urls: set[str] = set()

        def _add_media(u: str, kind: str) -> None:
            clean = html.unescape(u.replace("\\u0026", "&").replace("\\/", "/"))
            if clean.startswith("http") and clean not in seen_urls:
                seen_urls.add(clean)
                media_entries.append((clean, kind))

        # Parse embedded JSON script tags for carousel_media / video_versions / image_versions2
        for script in soup.find_all("script", attrs={"type": "application/json"}):
            raw_json = script.string
            if not raw_json or ("video_versions" not in raw_json and "carousel_media" not in raw_json and "image_versions2" not in raw_json):
                continue
            try:
                data = json.loads(raw_json)
            except Exception:
                continue
            self._walk_threads_json(data, _add_media)

        # Fallback to og:video / og:image meta tags
        if not media_entries:
            og_vid = soup.find("meta", attrs={"property": "og:video"})
            if og_vid and og_vid.get("content"):
                _add_media(str(og_vid["content"]), "video")
            else:
                og_img = soup.find("meta", attrs={"property": "og:image"})
                if og_img and og_img.get("content"):
                    _add_media(str(og_img["content"]), "photo")

        if not media_entries:
            raise RuntimeError("No media found in Threads post.")

        items: List[DownloadedItem] = []
        for idx, (m_url, m_type) in enumerate(
            media_entries[: self.settings.max_carousel_items], start=1
        ):
            ext = ".mp4" if m_type == "video" else ".jpg"
            dest = work_dir / f"threads_{idx:02d}{ext}"
            await self._http_download_file(
                m_url, dest, progress_cb=progress_cb if len(media_entries) == 1 else None
            )
            if m_type == "video":
                items.append(self._build_video_item(dest, work_dir, title))
            else:
                items.append(DownloadedItem(path=dest, media_type="photo", title=title))

        return DownloadResult(
            platform=Platform.THREADS,
            title=title,
            items=items,
            work_dir=work_dir,
        )

    def _walk_threads_json(self, node: Any, add_fn: Callable[[str, str], None]) -> None:
        if isinstance(node, dict):
            # Carousel container
            if isinstance(node.get("carousel_media"), list) and node["carousel_media"]:
                for child in node["carousel_media"]:
                    if isinstance(child, dict):
                        self._extract_threads_media_node(child, add_fn)
                return

            # Single post media
            if "video_versions" in node or "image_versions2" in node:
                # Only treat as primary post media if it looks like a post object
                if node.get("video_versions") or (
                    node.get("image_versions2") and node.get("original_width")
                ):
                    self._extract_threads_media_node(node, add_fn)

            for value in node.values():
                if isinstance(value, (dict, list)):
                    self._walk_threads_json(value, add_fn)
        elif isinstance(node, list):
            for item in node:
                if isinstance(item, (dict, list)):
                    self._walk_threads_json(item, add_fn)

    @staticmethod
    def _extract_threads_media_node(
        node: dict[str, Any], add_fn: Callable[[str, str], None]
    ) -> None:
        videos = node.get("video_versions")
        if isinstance(videos, list) and videos:
            best = max(
                (v for v in videos if isinstance(v, dict) and v.get("url")),
                key=lambda v: (v.get("width") or 0) * (v.get("height") or 0),
                default=None,
            )
            if best and best.get("url"):
                add_fn(str(best["url"]), "video")
                return

        img_info = node.get("image_versions2")
        if isinstance(img_info, dict):
            candidates = img_info.get("candidates")
            if isinstance(candidates, list) and candidates:
                best = max(
                    (c for c in candidates if isinstance(c, dict) and c.get("url")),
                    key=lambda c: (c.get("width") or 0) * (c.get("height") or 0),
                    default=None,
                )
                if best and best.get("url"):
                    add_fn(str(best["url"]), "photo")

    # ---- Snapchat Fallback (Spotlight + Public Stories via __NEXT_DATA__) ----

    async def _download_snapchat_fallback(
        self,
        url: str,
        work_dir: Path,
        progress_cb: Optional[ProgressHook],
    ) -> DownloadResult:
        async with httpx.AsyncClient(
            headers=DEFAULT_HEADERS, follow_redirects=True, timeout=30.0
        ) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            page_html = resp.text

        soup = BeautifulSoup(page_html, "html.parser")
        title = "Snapchat"
        og_title = soup.find("meta", attrs={"property": "og:title"})
        if og_title and og_title.get("content"):
            title = html.unescape(str(og_title["content"])).strip()[:160]

        media_entries: List[tuple[str, str]] = []
        seen: set[str] = set()

        def _add_snap(u: str, kind: str) -> None:
            if u.startswith("http") and u not in seen:
                seen.add(u)
                media_entries.append((u, kind))

        next_data_el = soup.find("script", id="__NEXT_DATA__")
        if next_data_el and next_data_el.string:
            try:
                next_data = json.loads(next_data_el.string)
                self._walk_snapchat_json(next_data, _add_snap)
            except Exception:
                pass

        # Fallback to JSON-LD VideoObject or og:video
        if not media_entries:
            for ld in soup.find_all("script", attrs={"type": "application/ld+json"}):
                if not ld.string:
                    continue
                try:
                    ld_obj = json.loads(ld.string)
                except Exception:
                    continue
                if isinstance(ld_obj, dict) and ld_obj.get("contentUrl"):
                    _add_snap(str(ld_obj["contentUrl"]), "video")

        if not media_entries:
            og_vid = soup.find("meta", attrs={"property": "og:video"})
            if og_vid and og_vid.get("content"):
                _add_snap(str(og_vid["content"]), "video")

        if not media_entries:
            raise RuntimeError("No public Snapchat video or story found at this link.")

        items: List[DownloadedItem] = []
        for idx, (m_url, m_type) in enumerate(
            media_entries[: self.settings.max_carousel_items], start=1
        ):
            ext = ".mp4" if m_type == "video" else ".jpg"
            dest = work_dir / f"snap_{idx:02d}{ext}"
            await self._http_download_file(
                m_url, dest, progress_cb=progress_cb if len(media_entries) == 1 else None
            )
            if m_type == "video":
                items.append(self._build_video_item(dest, work_dir, title))
            else:
                items.append(DownloadedItem(path=dest, media_type="photo", title=title))

        return DownloadResult(
            platform=Platform.SNAPCHAT,
            title=title,
            items=items,
            work_dir=work_dir,
        )

    def _walk_snapchat_json(self, node: Any, add_fn: Callable[[str, str], None]) -> None:
        if isinstance(node, dict):
            snap_urls = node.get("snapUrls")
            if isinstance(snap_urls, dict) and snap_urls.get("mediaUrl"):
                media_type = "photo" if node.get("snapMediaType") == 0 else "video"
                add_fn(str(snap_urls["mediaUrl"]), media_type)

            if node.get("mediaUrl") and isinstance(node["mediaUrl"], str):
                u = node["mediaUrl"]
                if "sc-cdn.net" in u:
                    kind = "photo" if u.lower().endswith((".jpg", ".jpeg", ".png", ".webp")) else "video"
                    add_fn(u, kind)

            if node.get("contentUrl") and isinstance(node["contentUrl"], str):
                add_fn(node["contentUrl"], "video")

            for value in node.values():
                if isinstance(value, (dict, list)):
                    self._walk_snapchat_json(value, add_fn)
        elif isinstance(node, list):
            for item in node:
                if isinstance(item, (dict, list)):
                    self._walk_snapchat_json(item, add_fn)

    # ------------------------------------------------------------------
    # Helpers: HTTP streaming download, ffprobe, thumbnails, cleanup
    # ------------------------------------------------------------------

    def _create_work_dir(self) -> Path:
        job_dir = self.settings.download_dir / f"job_{uuid.uuid4().hex[:12]}"
        job_dir.mkdir(parents=True, exist_ok=True)
        return job_dir

    async def _http_download_file(
        self,
        url: str,
        dest: Path,
        progress_cb: Optional[ProgressHook] = None,
    ) -> Path:
        max_bytes = self.settings.effective_max_file_size_mb * 1024 * 1024
        async with httpx.AsyncClient(
            headers=DEFAULT_HEADERS, follow_redirects=True, timeout=60.0
        ) as client:
            async with client.stream("GET", url) as resp:
                resp.raise_for_status()
                total = int(resp.headers.get("Content-Length") or 0)
                if total > max_bytes:
                    raise ValueError(
                        f"FILE_TOO_LARGE:{total / (1024 * 1024):.1f}"
                    )
                downloaded = 0
                with dest.open("wb") as fh:
                    async for chunk in resp.aiter_bytes(chunk_size=128 * 1024):
                        fh.write(chunk)
                        downloaded += len(chunk)
                        if downloaded > max_bytes:
                            raise ValueError(
                                f"FILE_TOO_LARGE:{downloaded / (1024 * 1024):.1f}"
                            )
                        if progress_cb:
                            progress_cb(downloaded, total)
        return dest

    def _collect_items_from_dir(
        self,
        work_dir: Path,
        expect_audio: bool,
        default_title: str,
        default_performer: str,
        default_duration: int = 0,
    ) -> List[DownloadedItem]:
        files = sorted(p for p in work_dir.iterdir() if p.is_file())
        media_files: List[Path] = []
        thumb_candidates: List[Path] = []

        for f in files:
            ext = f.suffix.lower()
            if expect_audio and ext in AUDIO_EXTENSIONS:
                media_files.append(f)
            elif not expect_audio and ext in VIDEO_EXTENSIONS:
                media_files.append(f)
            elif ext in IMAGE_EXTENSIONS:
                thumb_candidates.append(f)

        # If no videos/audio were found and we weren't expecting audio, treat images as photos
        if not media_files and not expect_audio and thumb_candidates:
            return [
                DownloadedItem(path=img, media_type="photo", title=default_title)
                for img in thumb_candidates
            ]

        items: List[DownloadedItem] = []
        for idx, media_path in enumerate(media_files):
            matching_thumb = self._find_matching_thumb(media_path, thumb_candidates)
            prepared_thumb = (
                self._prepare_thumbnail(matching_thumb, work_dir / f"thumb_{idx}.jpg")
                if matching_thumb
                else None
            )

            if expect_audio:
                duration = default_duration or self._probe_duration(media_path)
                items.append(
                    DownloadedItem(
                        path=media_path,
                        media_type="audio",
                        duration=duration,
                        thumb_path=prepared_thumb,
                        title=default_title,
                        performer=default_performer,
                    )
                )
            else:
                items.append(
                    self._build_video_item(
                        media_path,
                        work_dir,
                        default_title,
                        existing_thumb=prepared_thumb,
                    )
                )
        return items

    def _find_matching_thumb(
        self, media_path: Path, candidates: List[Path]
    ) -> Optional[Path]:
        for c in candidates:
            if c.stem == media_path.stem:
                return c
        return candidates[0] if len(candidates) == 1 else None

    def _build_video_item(
        self,
        video_path: Path,
        work_dir: Path,
        title: str,
        existing_thumb: Optional[Path] = None,
    ) -> DownloadedItem:
        width, height, duration = self._probe_video_metadata(video_path)
        thumb = existing_thumb
        if thumb is None:
            thumb = self._extract_video_thumbnail(
                video_path, work_dir / f"{video_path.stem}_thumb.jpg"
            )
        return DownloadedItem(
            path=video_path,
            media_type="video",
            width=width,
            height=height,
            duration=duration,
            thumb_path=thumb,
            title=title,
        )

    def _probe_video_metadata(self, path: Path) -> tuple[int, int, int]:
        if not self.ffprobe_bin:
            return 0, 0, 0
        try:
            cmd = [
                self.ffprobe_bin,
                "-v",
                "quiet",
                "-print_format",
                "json",
                "-show_format",
                "-show_streams",
                str(path),
            ]
            out = subprocess.check_output(cmd, timeout=15)
            data = json.loads(out.decode("utf-8", errors="ignore"))
            width = 0
            height = 0
            duration = 0
            for stream in data.get("streams") or []:
                if stream.get("codec_type") == "video":
                    width = int(stream.get("width") or 0)
                    height = int(stream.get("height") or 0)
                    # Check rotation metadata
                    tags = stream.get("tags") or {}
                    rot = str(tags.get("rotate") or "0")
                    if rot in ("90", "270", "-90"):
                        width, height = height, width
                    if stream.get("duration"):
                        duration = int(float(stream["duration"]))
                    break
            if not duration:
                fmt_dur = (data.get("format") or {}).get("duration")
                if fmt_dur:
                    duration = int(float(fmt_dur))
            return width, height, duration
        except Exception:
            return 0, 0, 0

    def _probe_duration(self, path: Path) -> int:
        _, _, dur = self._probe_video_metadata(path)
        return dur

    def _extract_video_thumbnail(self, video_path: Path, out_path: Path) -> Optional[Path]:
        if not self.ffmpeg_bin:
            return None
        try:
            raw_frame = out_path.with_suffix(".raw.jpg")
            cmd = [
                self.ffmpeg_bin,
                "-y",
                "-ss",
                "00:00:01",
                "-i",
                str(video_path),
                "-frames:v",
                "1",
                "-q:v",
                "4",
                str(raw_frame),
            ]
            subprocess.run(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=15,
                check=False,
            )
            if not raw_frame.exists():
                # Retry at 0 seconds for very short clips
                cmd[3] = "00:00:00"
                subprocess.run(
                    cmd,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=15,
                    check=False,
                )
            if raw_frame.exists():
                return self._prepare_thumbnail(raw_frame, out_path)
        except Exception:
            pass
        return None

    @staticmethod
    def _prepare_thumbnail(src: Path, dest: Path) -> Optional[Path]:
        """Resize & convert thumbnail to JPEG <= 320px and < 200KB for Telegram."""
        try:
            with Image.open(src) as img:
                img = img.convert("RGB")
                img.thumbnail((320, 320))
                img.save(dest, format="JPEG", quality=82, optimize=True)
            return dest
        except Exception:
            return None

    @staticmethod
    def _estimate_format_size(fmt: dict[str, Any], duration: Optional[float]) -> Optional[int]:
        size = fmt.get("filesize") or fmt.get("filesize_approx")
        if size:
            return int(size)
        tbr = fmt.get("tbr") or fmt.get("vbr") or fmt.get("abr")
        if tbr and duration:
            return int(float(tbr) * 1000 / 8 * float(duration))
        return None

    @staticmethod
    def _make_ydl_progress_hook(
        cb: Optional[ProgressHook],
        max_bytes: Optional[int] = None,
        cancel_check: Optional[Callable[[], bool]] = None,
    ) -> Callable[[dict[str, Any]], None]:
        def _hook(d: dict[str, Any]) -> None:
            if cancel_check and cancel_check():
                raise JobCancelledError("Cancelled by administrator")
            if d.get("status") == "downloading":
                downloaded = int(d.get("downloaded_bytes") or 0)
                total = int(d.get("total_bytes") or d.get("total_bytes_estimate") or 0)
                if max_bytes and (total > max_bytes or downloaded > max_bytes):
                    size_mb = max(total, downloaded) / (1024 * 1024)
                    raise ValueError(f"FILE_TOO_LARGE:{size_mb:.1f}")
                if cb:
                    cb(downloaded, total)
        return _hook
