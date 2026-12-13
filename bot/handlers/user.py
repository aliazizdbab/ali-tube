from __future__ import annotations

import asyncio
import logging
import time
import uuid
from dataclasses import dataclass
from typing import Dict, List, Optional

from telethon import Button, TelegramClient, events
from telethon.tl.types import DocumentAttributeAudio, DocumentAttributeVideo

from bot.config import Settings
from bot.database import Database
from bot.i18n import t
from bot.rate_limiter import RateLimiter
from bot.services.downloader import DownloadResult, MediaDownloader
from bot.services.platform import Platform, extract_supported_link
from bot.services.progress import (
    ThrottledProgressUpdater,
    build_progress_bar,
    format_duration,
)

logger = logging.getLogger(__name__)

SELECTION_TTL_SECONDS = 900  # 15 minutes


@dataclass
class PendingYouTubeSelection:
    user_id: int
    url: str
    title: str
    expires_at: float


class UserHandlers:
    def __init__(
        self,
        client: TelegramClient,
        settings: Settings,
        db: Database,
        rate_limiter: RateLimiter,
        downloader: MediaDownloader,
    ) -> None:
        self.client = client
        self.settings = settings
        self.db = db
        self.rate_limiter = rate_limiter
        self.downloader = downloader
        self._pending_yt: Dict[str, PendingYouTubeSelection] = {}

    def register(self) -> None:
        self.client.add_event_handler(
            self.on_start,
            events.NewMessage(pattern=r"^/start(?:@\w+)?(?:\s|$)", func=lambda e: e.is_private),
        )
        self.client.add_event_handler(
            self.on_help,
            events.NewMessage(pattern=r"^/help(?:@\w+)?(?:\s|$)", func=lambda e: e.is_private),
        )
        self.client.add_event_handler(
            self.on_lang,
            events.NewMessage(pattern=r"^/lang(?:@\w+)?(?:\s|$)", func=lambda e: e.is_private),
        )
        self.client.add_event_handler(
            self.on_quota,
            events.NewMessage(pattern=r"^/quota(?:@\w+)?(?:\s|$)", func=lambda e: e.is_private),
        )
        self.client.add_event_handler(
            self.on_myid,
            events.NewMessage(pattern=r"^/myid(?:@\w+)?(?:\s|$)", func=lambda e: e.is_private),
        )
        self.client.add_event_handler(
            self.on_lang_callback,
            events.CallbackQuery(pattern=rb"^lang:(ar|en)$"),
        )
        self.client.add_event_handler(
            self.on_youtube_callback,
            events.CallbackQuery(pattern=rb"^yt:([a-f0-9]+):([a-z0-9]+)$"),
        )
        self.client.add_event_handler(
            self.on_text_message,
            events.NewMessage(
                incoming=True,
                func=lambda e: e.is_private and bool(e.raw_text) and not e.raw_text.startswith("/"),
            ),
        )

    # ------------------------------------------------------------------
    # Commands
    # ------------------------------------------------------------------

    async def on_start(self, event: events.NewMessage.Event) -> None:
        sender = await event.get_sender()
        lang = await self.db.upsert_user(
            event.sender_id,
            getattr(sender, "username", None),
            getattr(sender, "first_name", None),
        )
        await event.reply(
            t(
                lang,
                "welcome",
                bot_name=self.settings.bot_name,
                max_limit=self.settings.max_limit_label,
            ),
            parse_mode="md",
        )

    async def on_help(self, event: events.NewMessage.Event) -> None:
        sender = await event.get_sender()
        lang = await self.db.upsert_user(
            event.sender_id,
            getattr(sender, "username", None),
            getattr(sender, "first_name", None),
        )
        await event.reply(
            t(lang, "help", bot_name=self.settings.bot_name),
            parse_mode="md",
        )

    async def on_lang(self, event: events.NewMessage.Event) -> None:
        sender = await event.get_sender()
        lang = await self.db.upsert_user(
            event.sender_id,
            getattr(sender, "username", None),
            getattr(sender, "first_name", None),
        )
        buttons = [
            [
                Button.inline("🇸🇦 العربية", b"lang:ar"),
                Button.inline("🇬🇧 English", b"lang:en"),
            ]
        ]
        await event.reply(t(lang, "choose_lang"), buttons=buttons, parse_mode="md")

    async def on_myid(self, event: events.NewMessage.Event) -> None:
        lang = await self.db.get_user_language(event.sender_id)
        await event.reply(t(lang, "my_id", user_id=event.sender_id), parse_mode="md")

    async def on_quota(self, event: events.NewMessage.Event) -> None:
        lang = await self.db.get_user_language(event.sender_id)
        q = await self.db.get_user_quota_status(event.sender_id)
        unlimited = t(lang, "quota_unlimited")
        await event.reply(
            t(
                lang,
                "quota_status",
                used_videos=q.used_videos_24h,
                video_limit=str(q.video_limit) if q.video_limit > 0 else unlimited,
                used_mb=q.used_mb_24h,
                mb_limit=f"{q.mb_limit} MB" if q.mb_limit > 0 else unlimited,
            ),
            parse_mode="md",
        )

    async def on_lang_callback(self, event: events.CallbackQuery.Event) -> None:
        new_lang = event.pattern_match.group(1).decode("utf-8")
        await self.db.set_user_language(event.sender_id, new_lang)
        await event.answer()
        await event.edit(t(new_lang, "lang_updated"), parse_mode="md")

    # ------------------------------------------------------------------
    # Incoming Link Message
    # ------------------------------------------------------------------

    async def on_text_message(self, event: events.NewMessage.Event) -> None:
        sender = await event.get_sender()
        user_id = event.sender_id
        lang = await self.db.upsert_user(
            user_id,
            getattr(sender, "username", None),
            getattr(sender, "first_name", None),
        )

        detected = extract_supported_link(event.raw_text)
        if not detected:
            await event.reply(t(lang, "unsupported_link"), parse_mode="md")
            return

        is_admin = user_id in self.settings.admin_ids
        if not is_admin and await self.db.is_bot_paused():
            await event.reply(t(lang, "bot_paused"), parse_mode="md")
            return

        if self.rate_limiter.is_user_busy(user_id):
            await event.reply(t(lang, "already_running"), parse_mode="md")
            return

        allowed, retry_after = self.rate_limiter.check_rate_limit(
            user_id, bypass=is_admin
        )
        if not allowed:
            await event.reply(
                t(lang, "rate_limited", seconds=retry_after),
                parse_mode="md",
            )
            return

        if not is_admin:
            quota = await self.db.get_user_quota_status(user_id)
            if quota.video_exceeded:
                await event.reply(
                    t(
                        lang,
                        "quota_video_exceeded",
                        used=quota.used_videos_24h,
                        limit=quota.video_limit,
                    ),
                    parse_mode="md",
                )
                return
            if quota.mb_exceeded:
                await event.reply(
                    t(
                        lang,
                        "quota_mb_exceeded",
                        used_mb=quota.used_mb_24h,
                        limit_mb=quota.mb_limit,
                    ),
                    parse_mode="md",
                )
                return

        if detected.platform == Platform.YOUTUBE:
            await self._handle_youtube_link(event, detected.url, lang)
        else:
            await self._handle_direct_platform_link(
                event, detected.platform, detected.url, lang
            )

    # ------------------------------------------------------------------
    # YouTube Flow (Inspect -> Quality Picker -> Download & Send)
    # ------------------------------------------------------------------

    async def _handle_youtube_link(
        self, event: events.NewMessage.Event, url: str, lang: str
    ) -> None:
        status_msg = await event.reply(t(lang, "fetching_info"), parse_mode="md")
        try:
            info = await self.downloader.inspect_youtube(url)
        except Exception as exc:
            logger.exception("YouTube inspect failed for %s", url)
            await self.db.log_download(
                user_id=event.sender_id,
                platform=Platform.YOUTUBE.value,
                url=url,
                media_type="video",
                status="failed",
                error=str(exc),
            )
            await status_msg.edit(
                t(
                    lang,
                    "download_failed",
                    platform=Platform.YOUTUBE.display_name,
                    error=self._short_error(exc),
                ),
                parse_mode="md",
            )
            return

        meta_parts: List[str] = []
        if info.uploader:
            meta_parts.append(f"👤 {info.uploader}")
        dur_str = format_duration(info.duration)
        if dur_str:
            meta_parts.append(f"⏱ {dur_str}")
        meta_line = " • ".join(meta_parts)

        if not info.qualities and not info.audio_fits:
            await status_msg.edit(
                t(
                    lang,
                    "video_too_large_for_limit",
                    title=self._clean_md(info.title),
                    meta=meta_line,
                    min_mb=info.min_video_mb or self.settings.effective_max_file_size_mb,
                    max_mb=self.settings.effective_max_file_size_mb,
                ),
                parse_mode="md",
            )
            await self.db.log_download(
                user_id=event.sender_id,
                platform=Platform.YOUTUBE.value,
                title=info.title,
                url=url,
                media_type="video",
                status="failed",
                error="Exceeds single-file size limit",
            )
            return

        self._prune_expired_selections()
        token = uuid.uuid4().hex[:10]
        self._pending_yt[token] = PendingYouTubeSelection(
            user_id=event.sender_id,
            url=url,
            title=info.title,
            expires_at=time.monotonic() + SELECTION_TTL_SECONDS,
        )

        # Build 2-column quality grid
        buttons: List[List[Button]] = []
        row: List[Button] = []
        for q in info.qualities:
            row.append(Button.inline(q.label, f"yt:{token}:{q.code}".encode("utf-8")))
            if len(row) == 2:
                buttons.append(row)
                row = []
        if row:
            buttons.append(row)

        if info.audio_fits:
            buttons.append(
                [Button.inline(t(lang, "btn_audio_mp3"), f"yt:{token}:mp3".encode("utf-8"))]
            )
        buttons.append(
            [Button.inline(t(lang, "btn_cancel"), f"yt:{token}:cancel".encode("utf-8"))]
        )

        if not info.qualities and info.min_video_mb:
            prompt_text = t(
                lang,
                "video_too_large_for_limit",
                title=self._clean_md(info.title),
                meta=meta_line,
                min_mb=info.min_video_mb,
                max_mb=self.settings.effective_max_file_size_mb,
            )
        else:
            prompt_text = t(
                lang,
                "select_quality",
                title=self._clean_md(info.title),
                meta=meta_line,
            )

        await status_msg.edit(
            prompt_text,
            buttons=buttons,
            parse_mode="md",
        )

    async def on_youtube_callback(self, event: events.CallbackQuery.Event) -> None:
        token = event.pattern_match.group(1).decode("utf-8")
        choice = event.pattern_match.group(2).decode("utf-8")
        user_id = event.sender_id
        lang = await self.db.get_user_language(user_id)

        self._prune_expired_selections()
        pending = self._pending_yt.get(token)
        if not pending or pending.user_id != user_id:
            await event.answer(t(lang, "expired_selection"), alert=True)
            return

        if choice == "cancel":
            self._pending_yt.pop(token, None)
            await event.answer()
            await event.edit(t(lang, "cancelled"), parse_mode="md")
            return

        if self.rate_limiter.is_user_busy(user_id):
            await event.answer(t(lang, "already_running"), alert=True)
            return

        self._pending_yt.pop(token, None)
        await event.answer()

        status_msg = await event.get_message()
        if self.rate_limiter.would_queue():
            await status_msg.edit(t(lang, "queued"), parse_mode="md")

        async with self.rate_limiter.acquire_job(user_id):
            await self._execute_download_and_send(
                chat_id=event.chat_id,
                user_id=user_id,
                platform=Platform.YOUTUBE,
                url=pending.url,
                status_msg=status_msg,
                lang=lang,
                youtube_quality=choice,
            )

    # ------------------------------------------------------------------
    # Direct Platform Flow (TikTok, Instagram, Threads, Snapchat)
    # ------------------------------------------------------------------

    async def _handle_direct_platform_link(
        self,
        event: events.NewMessage.Event,
        platform: Platform,
        url: str,
        lang: str,
    ) -> None:
        initial_text = (
            t(lang, "queued")
            if self.rate_limiter.would_queue()
            else t(lang, "downloading", platform=platform.display_name, progress="")
        )
        status_msg = await event.reply(initial_text, parse_mode="md")

        async with self.rate_limiter.acquire_job(event.sender_id):
            await self._execute_download_and_send(
                chat_id=event.chat_id,
                user_id=event.sender_id,
                platform=platform,
                url=url,
                status_msg=status_msg,
                lang=lang,
                youtube_quality=None,
            )

    # ------------------------------------------------------------------
    # Shared Download -> Upload -> Cleanup Pipeline
    # ------------------------------------------------------------------

    async def _execute_download_and_send(
        self,
        chat_id: int,
        user_id: int,
        platform: Platform,
        url: str,
        status_msg,
        lang: str,
        youtube_quality: Optional[str],
    ) -> None:
        loop = asyncio.get_running_loop()
        updater = ThrottledProgressUpdater(
            lambda txt: status_msg.edit(txt, parse_mode="md"),
            min_interval=2.5,
        )

        def on_download_progress(done: int, total: int) -> None:
            bar = build_progress_bar(done, total)
            text = t(lang, "downloading", platform=platform.display_name, progress=bar)
            loop.call_soon_threadsafe(asyncio.create_task, updater.update(text))

        def on_upload_progress(sent: int, total: int) -> None:
            bar = build_progress_bar(sent, total)
            text = t(lang, "uploading", progress=bar)
            asyncio.create_task(updater.update(text))

        result: Optional[DownloadResult] = None
        try:
            await updater.update(
                t(lang, "downloading", platform=platform.display_name, progress=""),
                force=True,
            )

            if platform == Platform.YOUTUBE and youtube_quality:
                result = await self.downloader.download_youtube(
                    url, youtube_quality, progress_cb=on_download_progress
                )
            else:
                result = await self.downloader.download_direct(
                    platform, url, progress_cb=on_download_progress
                )

            if not result.items:
                await status_msg.edit(t(lang, "no_media_found"), parse_mode="md")
                await self.db.log_download(
                    user_id=user_id,
                    platform=platform.value,
                    url=url,
                    media_type="unknown",
                    status="failed",
                    error="No media found",
                )
                return

            # Validate individual file sizes against Telegram MTProto 2GB limit
            max_bytes = self.settings.effective_max_file_size_mb * 1024 * 1024
            for item in result.items:
                sz = item.path.stat().st_size
                if sz > max_bytes:
                    await status_msg.edit(
                        t(
                            lang,
                            "file_too_large",
                            size_mb=sz / (1024 * 1024),
                            max_mb=self.settings.effective_max_file_size_mb,
                        ),
                        parse_mode="md",
                    )
                    await self.db.log_download(
                        user_id=user_id,
                        platform=platform.value,
                        url=url,
                        media_type=item.media_type,
                        quality=result.quality_label,
                        file_size_bytes=sz,
                        status="failed",
                        error="File too large",
                    )
                    return

            if user_id not in self.settings.admin_ids:
                quota = await self.db.get_user_quota_status(user_id)
                if quota.mb_limit > 0:
                    total_mb = result.total_size_bytes / (1024 * 1024)
                    remaining_mb = quota.remaining_mb or 0.0
                    if total_mb > remaining_mb:
                        await status_msg.edit(
                            t(
                                lang,
                                "quota_file_exceeds_remaining",
                                file_mb=total_mb,
                                remaining_mb=remaining_mb,
                            ),
                            parse_mode="md",
                        )
                        return

            await updater.update(t(lang, "uploading", progress=""), force=True)
            caption = self._build_caption(result.title, lang)

            if len(result.items) == 1:
                item = result.items[0]
                await self._send_single_item(
                    chat_id=chat_id,
                    item=item,
                    caption=caption,
                    progress_cb=on_upload_progress,
                )
                logged_type = item.media_type
            else:
                await self._send_album(
                    chat_id=chat_id,
                    result=result,
                    caption=caption,
                    progress_cb=on_upload_progress,
                )
                logged_type = "carousel"

            await self.db.log_download(
                user_id=user_id,
                platform=platform.value,
                title=result.title,
                url=url,
                media_type=logged_type,
                quality=result.quality_label,
                file_size_bytes=result.total_size_bytes,
                status="success",
            )

            try:
                await status_msg.delete()
            except Exception:
                pass

        except ValueError as exc:
            msg = str(exc)
            if msg.startswith("FILE_TOO_LARGE:"):
                size_mb = float(msg.split(":", 1)[1])
                await status_msg.edit(
                    t(
                        lang,
                        "file_too_large",
                        size_mb=size_mb,
                        max_mb=self.settings.max_file_size_mb,
                    ),
                    parse_mode="md",
                )
            else:
                await status_msg.edit(
                    t(
                        lang,
                        "download_failed",
                        platform=platform.display_name,
                        error=self._short_error(exc),
                    ),
                    parse_mode="md",
                )
            await self.db.log_download(
                user_id=user_id,
                platform=platform.value,
                url=url,
                media_type="video",
                status="failed",
                error=str(exc),
            )
        except Exception as exc:
            logger.exception("Download/upload failed for %s (%s)", platform.value, url)
            await self.db.log_download(
                user_id=user_id,
                platform=platform.value,
                url=url,
                media_type="video",
                status="failed",
                error=str(exc),
            )
            await status_msg.edit(
                t(
                    lang,
                    "download_failed",
                    platform=platform.display_name,
                    error=self._short_error(exc),
                ),
                parse_mode="md",
            )
        finally:
            if result is not None:
                result.cleanup()

    async def _send_single_item(
        self,
        chat_id: int,
        item,
        caption: str,
        progress_cb,
    ) -> None:
        thumb = str(item.thumb_path) if item.thumb_path and item.thumb_path.exists() else None
        if item.media_type == "video":
            attrs = [
                DocumentAttributeVideo(
                    duration=item.duration,
                    w=item.width or 720,
                    h=item.height or 1280,
                    supports_streaming=True,
                )
            ]
            await self.client.send_file(
                chat_id,
                file=str(item.path),
                caption=caption,
                thumb=thumb,
                attributes=attrs,
                supports_streaming=True,
                progress_callback=progress_cb,
                parse_mode="md",
            )
        elif item.media_type == "audio":
            attrs = [
                DocumentAttributeAudio(
                    duration=item.duration,
                    title=item.title[:100] if item.title else "Audio",
                    performer=item.performer[:100] if item.performer else self.settings.bot_name,
                )
            ]
            await self.client.send_file(
                chat_id,
                file=str(item.path),
                caption=caption,
                thumb=thumb,
                attributes=attrs,
                progress_callback=progress_cb,
                parse_mode="md",
            )
        else:
            await self.client.send_file(
                chat_id,
                file=str(item.path),
                caption=caption,
                progress_callback=progress_cb,
                parse_mode="md",
            )

    async def _send_album(
        self,
        chat_id: int,
        result: DownloadResult,
        caption: str,
        progress_cb,
    ) -> None:
        files = [str(item.path) for item in result.items]
        captions = [caption] + [""] * (len(files) - 1)
        await self.client.send_file(
            chat_id,
            file=files,
            caption=captions,
            supports_streaming=True,
            progress_callback=progress_cb,
            parse_mode="md",
        )

    # ------------------------------------------------------------------
    # Utilities
    # ------------------------------------------------------------------

    def _build_caption(self, title: str, lang: str) -> str:
        footer = t(lang, "caption_footer", bot_name=self.settings.bot_name)
        clean_title = self._clean_md(title.strip())
        if not clean_title:
            return footer
        # Telegram caption limit is 1024 chars
        max_title_len = 900
        if len(clean_title) > max_title_len:
            clean_title = clean_title[: max_title_len - 1] + "…"
        return f"{clean_title}\n\n{footer}"

    @staticmethod
    def _clean_md(text: str) -> str:
        return text.replace("`", "'").replace("*", "").replace("_", " ").strip()

    @staticmethod
    def _short_error(exc: Exception) -> str:
        raw = str(exc).strip().splitlines()[0] if str(exc).strip() else exc.__class__.__name__
        return raw.replace("`", "'")[:180]

    def _prune_expired_selections(self) -> None:
        now = time.monotonic()
        expired = [k for k, v in self._pending_yt.items() if v.expires_at <= now]
        for k in expired:
            self._pending_yt.pop(k, None)
