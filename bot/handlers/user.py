from __future__ import annotations

import asyncio
import logging
import time
import uuid
from dataclasses import dataclass
from typing import Dict, List, Optional

from telethon import Button, TelegramClient, events, utils
from telethon.tl.types import DocumentAttributeAudio, DocumentAttributeVideo

from bot.config import Settings
from bot.database import Database, RuntimeBotSettings
from bot.i18n import t
from bot.rate_limiter import ActiveJob, JobCancelledError, RateLimiter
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
    channel: str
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
    # Access, Moderation & Admin Alerts
    # ------------------------------------------------------------------

    async def _is_admin(self, user_id: int) -> bool:
        return await self.db.is_admin(user_id, self.settings.admin_ids)

    async def _register_and_check_access(
        self, event: events.NewMessage.Event, allow_unapproved_on_start: bool = False
    ) -> tuple[bool, str, bool, str]:
        """Returns (allowed, lang, is_admin, display_name)."""
        sender = await event.get_sender()
        user_id = event.sender_id
        first_name = getattr(sender, "first_name", "") or ""
        username = getattr(sender, "username", "") or ""
        is_admin = await self._is_admin(user_id)

        lang, is_new = await self.db.upsert_user(
            user_id, username, first_name, is_admin=is_admin
        )
        rt = await self.db.get_runtime_settings()

        if is_new and not is_admin:
            asyncio.create_task(
                self._notify_admins_about_new_user(
                    user_id=user_id,
                    first_name=first_name,
                    username=username,
                    needs_approval=rt.approval_required,
                    rt=rt,
                )
            )

        if is_admin:
            return True, lang, True, first_name or str(user_id)

        rec = await self.db.get_user_record(user_id)
        if rec and rec.get("is_banned"):
            reason = str(rec.get("ban_reason") or "").strip()
            reason_txt = f"\nالسبب: {reason}" if reason else ""
            await event.reply(t(lang, "user_banned", reason=reason_txt), parse_mode="md")
            return False, lang, False, first_name or str(user_id)

        approval = str((rec or {}).get("approval_status") or "approved")
        if approval == "rejected":
            await event.reply(t(lang, "approval_rejected"), parse_mode="md")
            return False, lang, False, first_name or str(user_id)
        if approval == "pending":
            await event.reply(
                t(lang, "approval_pending", bot_name=self.settings.bot_name),
                parse_mode="md",
            )
            return False, lang, False, first_name or str(user_id)

        return True, lang, False, first_name or str(user_id)

    async def _notify_admins_about_new_user(
        self,
        user_id: int,
        first_name: str,
        username: str,
        needs_approval: bool,
        rt: RuntimeBotSettings,
    ) -> None:
        if needs_approval and not rt.notify_approval_request:
            return
        if not needs_approval and not rt.notify_new_user:
            return

        admin_ids = await self.db.get_all_admin_ids(self.settings.admin_ids)
        uname = f"(@{username})" if username else ""
        clean_name = self._clean_md(first_name) or "User"

        for aid in admin_ids:
            try:
                alang = await self.db.get_user_language(aid)
                if needs_approval:
                    text = t(
                        alang,
                        "admin_alert_approval",
                        name=clean_name,
                        username=uname,
                        user_id=user_id,
                    )
                    buttons = [
                        [
                            Button.inline("✅ موافقة", f"adm:appr:{user_id}".encode()),
                            Button.inline("❌ رفض", f"adm:rejt:{user_id}".encode()),
                        ]
                    ]
                    await self.client.send_message(
                        aid, text, buttons=buttons, parse_mode="md"
                    )
                else:
                    text = t(
                        alang,
                        "admin_alert_new_user",
                        name=clean_name,
                        username=uname,
                        user_id=user_id,
                    )
                    await self.client.send_message(aid, text, parse_mode="md")
            except Exception:
                pass

    async def _notify_admins_large_file(
        self,
        user_id: int,
        user_name: str,
        platform: Platform,
        quality: str,
        size_mb: float,
        title: str,
        rt: RuntimeBotSettings,
    ) -> None:
        if rt.notify_large_file_mb <= 0 or size_mb < rt.notify_large_file_mb:
            return
        admin_ids = await self.db.get_all_admin_ids(self.settings.admin_ids)
        for aid in admin_ids:
            if aid == user_id:
                continue
            try:
                alang = await self.db.get_user_language(aid)
                text = t(
                    alang,
                    "admin_alert_large_file",
                    name=self._clean_md(user_name) or str(user_id),
                    user_id=user_id,
                    platform=platform.display_name,
                    quality=quality,
                    size_mb=size_mb,
                    title=self._clean_md(title)[:90],
                )
                await self.client.send_message(aid, text, parse_mode="md")
            except Exception:
                pass

    # ------------------------------------------------------------------
    # Commands
    # ------------------------------------------------------------------

    async def on_start(self, event: events.NewMessage.Event) -> None:
        allowed, lang, _, _ = await self._register_and_check_access(event)
        if not allowed:
            return
        rt = await self.db.get_runtime_settings()
        custom = rt.welcome_message_ar if lang == "ar" else rt.welcome_message_en
        text = custom or t(
            lang,
            "welcome",
            bot_name=self.settings.bot_name,
            max_limit=self.settings.max_limit_label,
        )
        await event.reply(text, parse_mode="md")

    async def on_help(self, event: events.NewMessage.Event) -> None:
        allowed, lang, _, _ = await self._register_and_check_access(event)
        if not allowed:
            return
        await event.reply(
            t(lang, "help", bot_name=self.settings.bot_name),
            parse_mode="md",
        )

    async def on_lang(self, event: events.NewMessage.Event) -> None:
        allowed, lang, _, _ = await self._register_and_check_access(event)
        if not allowed:
            return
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
        allowed, lang, _, _ = await self._register_and_check_access(event)
        if not allowed:
            return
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
        allowed, lang, is_admin, user_name = await self._register_and_check_access(event)
        if not allowed:
            return

        user_id = event.sender_id
        detected = extract_supported_link(event.raw_text)
        if not detected:
            await event.reply(t(lang, "unsupported_link"), parse_mode="md")
            return

        rt = await self.db.get_runtime_settings()
        if not is_admin and rt.bot_paused:
            custom_maint = (
                rt.maintenance_message_ar if lang == "ar" else rt.maintenance_message_en
            )
            await event.reply(custom_maint or t(lang, "bot_paused"), parse_mode="md")
            return

        if not is_admin and not rt.enabled_platforms.get(detected.platform.value, True):
            await event.reply(
                t(lang, "platform_disabled", platform=detected.platform.display_name),
                parse_mode="md",
            )
            return

        if self.rate_limiter.is_user_busy(user_id):
            await event.reply(t(lang, "already_running"), parse_mode="md")
            return

        ok_rate, retry_after = self.rate_limiter.check_rate_limit(
            user_id, bypass=is_admin
        )
        if not ok_rate:
            await event.reply(
                t(lang, "rate_limited", seconds=retry_after),
                parse_mode="md",
            )
            return

        quota = await self.db.get_user_quota_status(user_id)
        if not is_admin:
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
            await self._handle_youtube_link(
                event, detected.url, lang, is_admin, user_name, rt, quota
            )
        else:
            await self._handle_direct_platform_link(
                event, detected.platform, detected.url, lang, is_admin, user_name, rt, quota
            )

    # ------------------------------------------------------------------
    # YouTube Flow
    # ------------------------------------------------------------------

    async def _handle_youtube_link(
        self,
        event: events.NewMessage.Event,
        url: str,
        lang: str,
        is_admin: bool,
        user_name: str,
        rt: RuntimeBotSettings,
        quota,
    ) -> None:
        status_msg = await event.reply(t(lang, "fetching_info"), parse_mode="md")
        max_file_mb = None if is_admin else (quota.max_file_mb or None)
        max_dur_min = None if is_admin else (quota.max_duration_min or None)
        max_res = None if is_admin else (quota.max_resolution or None)
        blocked_kw = None if is_admin else rt.blocked_keywords

        try:
            info = await self.downloader.inspect_youtube(
                url,
                max_file_mb=max_file_mb,
                max_duration_min=max_dur_min,
                max_resolution=max_res,
                blocked_keywords=blocked_kw,
            )
        except ValueError as exc:
            await self._handle_filter_value_error(
                status_msg, event.sender_id, Platform.YOUTUBE, url, lang, exc
            )
            return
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

        eff_cap_mb = self.downloader._effective_max_mb(max_file_mb)
        if not info.qualities and not info.audio_fits:
            await status_msg.edit(
                t(
                    lang,
                    "video_too_large_for_limit",
                    title=self._clean_md(info.title),
                    meta=meta_line,
                    min_mb=info.min_video_mb or eff_cap_mb,
                    max_mb=eff_cap_mb,
                ),
                parse_mode="md",
            )
            await self.db.log_download(
                user_id=event.sender_id,
                platform=Platform.YOUTUBE.value,
                title=info.title,
                channel=info.uploader,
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
            channel=info.uploader,
            expires_at=time.monotonic() + SELECTION_TTL_SECONDS,
        )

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
                max_mb=eff_cap_mb,
            )
        else:
            prompt_text = t(
                lang,
                "select_quality",
                title=self._clean_md(info.title),
                meta=meta_line,
            )

        await status_msg.edit(prompt_text, buttons=buttons, parse_mode="md")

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

        sender = await event.get_sender()
        user_name = getattr(sender, "first_name", "") or str(user_id)
        is_admin = await self._is_admin(user_id)
        rt = await self.db.get_runtime_settings()
        quota = await self.db.get_user_quota_status(user_id)

        status_msg = await event.get_message()
        if self.rate_limiter.would_queue():
            await status_msg.edit(t(lang, "queued"), parse_mode="md")

        try:
            async with self.rate_limiter.acquire_job(
                user_id=user_id,
                user_name=user_name,
                platform=Platform.YOUTUBE.value,
                url=pending.url,
                title=pending.title,
            ) as job:
                await self._execute_download_and_send(
                    chat_id=event.chat_id,
                    user_id=user_id,
                    user_name=user_name,
                    is_admin=is_admin,
                    platform=Platform.YOUTUBE,
                    url=pending.url,
                    status_msg=status_msg,
                    lang=lang,
                    youtube_quality=choice,
                    rt=rt,
                    quota=quota,
                    job=job,
                )
        except (JobCancelledError, asyncio.CancelledError):
            try:
                await status_msg.edit(t(lang, "job_cancelled"), parse_mode="md")
            except Exception:
                pass

    # ------------------------------------------------------------------
    # Direct Platform Flow
    # ------------------------------------------------------------------

    async def _handle_direct_platform_link(
        self,
        event: events.NewMessage.Event,
        platform: Platform,
        url: str,
        lang: str,
        is_admin: bool,
        user_name: str,
        rt: RuntimeBotSettings,
        quota,
    ) -> None:
        initial_text = (
            t(lang, "queued")
            if self.rate_limiter.would_queue()
            else t(lang, "downloading", platform=platform.display_name, progress="")
        )
        status_msg = await event.reply(initial_text, parse_mode="md")

        try:
            async with self.rate_limiter.acquire_job(
                user_id=event.sender_id,
                user_name=user_name,
                platform=platform.value,
                url=url,
            ) as job:
                await self._execute_download_and_send(
                    chat_id=event.chat_id,
                    user_id=event.sender_id,
                    user_name=user_name,
                    is_admin=is_admin,
                    platform=platform,
                    url=url,
                    status_msg=status_msg,
                    lang=lang,
                    youtube_quality=None,
                    rt=rt,
                    quota=quota,
                    job=job,
                )
        except (JobCancelledError, asyncio.CancelledError):
            try:
                await status_msg.edit(t(lang, "job_cancelled"), parse_mode="md")
            except Exception:
                pass

    # ------------------------------------------------------------------
    # Shared Cache -> Download -> Upload -> Cleanup Pipeline
    # ------------------------------------------------------------------

    @staticmethod
    def _make_cache_key(platform: Platform, url: str, quality: str) -> str:
        clean_url = url.strip().split("&si=")[0].split("?si=")[0]
        return f"mtproto|{platform.value}|{clean_url}|{quality or 'best'}"

    async def _execute_download_and_send(
        self,
        chat_id: int,
        user_id: int,
        user_name: str,
        is_admin: bool,
        platform: Platform,
        url: str,
        status_msg,
        lang: str,
        youtube_quality: Optional[str],
        rt: RuntimeBotSettings,
        quota,
        job: ActiveJob,
    ) -> None:
        cache_key = self._make_cache_key(platform, url, youtube_quality or "best")

        # 1. Try Telegram file_id cache (0 MB bandwidth!)
        if rt.cache_enabled:
            cached = await self.db.get_cached_media(cache_key)
            if cached:
                try:
                    await status_msg.edit(t(lang, "cache_hit_sending"), parse_mode="md")
                    caption = self._build_caption(cached.title, lang)
                    await self.client.send_file(
                        chat_id,
                        file=cached.file_id,
                        caption=caption,
                        supports_streaming=True,
                        parse_mode="md",
                    )
                    await self.db.record_cache_hit(cache_key, cached.file_size_bytes)
                    await self.db.log_download(
                        user_id=user_id,
                        platform=platform.value,
                        title=cached.title,
                        channel=cached.channel,
                        url=url,
                        media_type=cached.media_type,
                        quality=cached.quality,
                        file_size_bytes=cached.file_size_bytes,
                        status="success",
                        from_cache=True,
                    )
                    try:
                        await status_msg.delete()
                    except Exception:
                        pass
                    return
                except Exception as exc:
                    logger.info("Cached file_id failed, downloading fresh: %s", exc)

        loop = asyncio.get_running_loop()
        updater = ThrottledProgressUpdater(
            lambda txt: status_msg.edit(txt, parse_mode="md"),
            min_interval=2.5,
        )

        def on_download_progress(done: int, total: int) -> None:
            if total > 0:
                job.progress_pct = min(100, int(done * 100 / total))
            bar = build_progress_bar(done, total)
            text = t(lang, "downloading", platform=platform.display_name, progress=bar)
            loop.call_soon_threadsafe(asyncio.create_task, updater.update(text))

        def on_upload_progress(sent: int, total: int) -> None:
            if job.cancelled:
                raise JobCancelledError("Cancelled during upload")
            if total > 0:
                job.progress_pct = min(100, int(sent * 100 / total))
            bar = build_progress_bar(sent, total)
            text = t(lang, "uploading", progress=bar)
            asyncio.create_task(updater.update(text))

        max_file_mb = None if is_admin else (quota.max_file_mb or None)
        max_dur_min = None if is_admin else (quota.max_duration_min or None)
        max_res = None if is_admin else (quota.max_resolution or None)
        blocked_kw = None if is_admin else rt.blocked_keywords

        result: Optional[DownloadResult] = None
        try:
            job.stage = "downloading"
            await updater.update(
                t(lang, "downloading", platform=platform.display_name, progress=""),
                force=True,
            )

            if platform == Platform.YOUTUBE and youtube_quality:
                result = await self.downloader.download_youtube(
                    url,
                    youtube_quality,
                    progress_cb=on_download_progress,
                    max_file_mb=max_file_mb,
                    max_duration_min=max_dur_min,
                    max_resolution=max_res,
                    blocked_keywords=blocked_kw,
                    cancel_check=lambda: job.cancelled,
                )
            else:
                result = await self.downloader.download_direct(
                    platform,
                    url,
                    progress_cb=on_download_progress,
                    max_file_mb=max_file_mb,
                    max_duration_min=max_dur_min,
                    max_resolution=max_res,
                    blocked_keywords=blocked_kw,
                    cancel_check=lambda: job.cancelled,
                )

            if job.cancelled:
                raise JobCancelledError("Cancelled before upload")

            job.title = result.title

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

            eff_max_mb = self.downloader._effective_max_mb(max_file_mb)
            max_bytes = eff_max_mb * 1024 * 1024
            for item in result.items:
                sz = item.path.stat().st_size
                if sz > max_bytes:
                    await status_msg.edit(
                        t(
                            lang,
                            "file_too_large",
                            size_mb=sz / (1024 * 1024),
                            max_mb=eff_max_mb,
                        ),
                        parse_mode="md",
                    )
                    await self.db.log_download(
                        user_id=user_id,
                        platform=platform.value,
                        title=result.title,
                        channel=result.channel,
                        url=url,
                        media_type=item.media_type,
                        quality=result.quality_label,
                        file_size_bytes=sz,
                        status="failed",
                        error="File too large",
                    )
                    return

            if not is_admin and quota.mb_limit > 0:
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

            job.stage = "uploading"
            job.progress_pct = 0
            await updater.update(t(lang, "uploading", progress=""), force=True)
            caption = self._build_caption(result.title, lang)

            if len(result.items) == 1:
                item = result.items[0]
                sent_msg = await self._send_single_item(
                    chat_id=chat_id,
                    item=item,
                    caption=caption,
                    progress_cb=on_upload_progress,
                )
                logged_type = item.media_type

                # Save Telegram file_id in cache for 0-MB future hits
                if rt.cache_enabled and sent_msg and getattr(sent_msg, "media", None):
                    try:
                        fid = utils.pack_bot_file_id(sent_msg.media)
                        if fid:
                            await self.db.save_cached_media(
                                cache_key=cache_key,
                                platform=platform.value,
                                url=url,
                                quality=result.quality_label,
                                media_type=item.media_type,
                                title=result.title,
                                channel=result.channel,
                                file_id=fid,
                                file_size_bytes=result.total_size_bytes,
                            )
                    except Exception:
                        pass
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
                channel=result.channel,
                url=url,
                media_type=logged_type,
                quality=result.quality_label,
                file_size_bytes=result.total_size_bytes,
                status="success",
            )

            size_mb = result.total_size_bytes / (1024 * 1024)
            asyncio.create_task(
                self._notify_admins_large_file(
                    user_id=user_id,
                    user_name=user_name,
                    platform=platform,
                    quality=result.quality_label,
                    size_mb=size_mb,
                    title=result.title,
                    rt=rt,
                )
            )

            try:
                await status_msg.delete()
            except Exception:
                pass

        except (JobCancelledError, asyncio.CancelledError):
            await self.db.log_download(
                user_id=user_id,
                platform=platform.value,
                title=result.title if result else "",
                url=url,
                media_type="video",
                status="failed",
                error="Cancelled by admin",
            )
            raise
        except ValueError as exc:
            await self._handle_filter_value_error(
                status_msg, user_id, platform, url, lang, exc, max_file_mb=max_file_mb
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

    async def _handle_filter_value_error(
        self,
        status_msg,
        user_id: int,
        platform: Platform,
        url: str,
        lang: str,
        exc: ValueError,
        max_file_mb: Optional[int] = None,
    ) -> None:
        msg = str(exc)
        if msg.startswith("FILE_TOO_LARGE:"):
            size_mb = float(msg.split(":", 1)[1])
            await status_msg.edit(
                t(
                    lang,
                    "file_too_large",
                    size_mb=size_mb,
                    max_mb=self.downloader._effective_max_mb(max_file_mb),
                ),
                parse_mode="md",
            )
        elif msg.startswith("DURATION_TOO_LONG:"):
            parts = msg.split(":")
            dur_m = float(parts[1])
            max_m = int(parts[2])
            await status_msg.edit(
                t(lang, "duration_too_long", duration_min=dur_m, max_min=max_m),
                parse_mode="md",
            )
        elif msg.startswith("CONTENT_BLOCKED:"):
            await status_msg.edit(t(lang, "content_blocked"), parse_mode="md")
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
            error=msg,
        )

    async def _send_single_item(
        self,
        chat_id: int,
        item,
        caption: str,
        progress_cb,
    ):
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
            return await self.client.send_file(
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
            return await self.client.send_file(
                chat_id,
                file=str(item.path),
                caption=caption,
                thumb=thumb,
                attributes=attrs,
                progress_callback=progress_cb,
                parse_mode="md",
            )
        else:
            return await self.client.send_file(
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

    def _build_caption(self, title: str, lang: str) -> str:
        footer = t(lang, "caption_footer", bot_name=self.settings.bot_name)
        clean_title = self._clean_md(title.strip())
        if not clean_title:
            return footer
        if len(clean_title) > 900:
            clean_title = clean_title[:899] + "…"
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
