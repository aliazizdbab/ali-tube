from __future__ import annotations

import asyncio
import datetime
import logging
import time
import uuid
from dataclasses import dataclass
from typing import Dict, List, Optional

from telegram import (
    BotCommand,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputMediaPhoto,
    InputMediaVideo,
    Update,
)
from telegram.constants import ChatAction, ChatType, ParseMode
from telegram.error import BadRequest, RetryAfter
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from bot.admin_api import BotRuntimeBridge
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
    format_size,
)

logger = logging.getLogger(__name__)

SELECTION_TTL_SECONDS = 900


@dataclass
class PendingYouTubeSelection:
    user_id: int
    url: str
    title: str
    expires_at: float


def _to_ptb_md(text: str) -> str:
    """Convert **bold** to Telegram legacy Markdown *bold* safely."""
    return text.replace("**", "*")


class BotApiRunner:
    def __init__(
        self,
        settings: Settings,
        db: Database,
        rate_limiter: RateLimiter,
        downloader: MediaDownloader,
    ) -> None:
        self.settings = settings
        self.db = db
        self.rate_limiter = rate_limiter
        self.downloader = downloader
        self._pending_yt: Dict[str, PendingYouTubeSelection] = {}

    def build_application(self) -> Application:
        builder = (
            Application.builder()
            .token(self.settings.bot_token)
            .read_timeout(120)
            .write_timeout(180)
            .connect_timeout(30)
            .pool_timeout(30)
            .concurrent_updates(True)
        )
        if self.settings.proxy_url:
            builder = builder.proxy(self.settings.proxy_url).get_updates_proxy(
                self.settings.proxy_url
            )

        app = builder.build()

        private_filter = filters.ChatType.PRIVATE
        app.add_handler(CommandHandler("start", self.on_start, filters=private_filter))
        app.add_handler(CommandHandler("help", self.on_help, filters=private_filter))
        app.add_handler(CommandHandler("lang", self.on_lang, filters=private_filter))
        app.add_handler(CommandHandler("quota", self.on_quota, filters=private_filter))
        app.add_handler(CommandHandler("myid", self.on_myid, filters=private_filter))
        app.add_handler(CommandHandler("stats", self.on_stats, filters=private_filter))
        app.add_handler(CommandHandler("users", self.on_users, filters=private_filter))
        app.add_handler(CommandHandler("user", self.on_user_detail, filters=private_filter))
        app.add_handler(CommandHandler("history", self.on_history, filters=private_filter))
        app.add_handler(CommandHandler("setlimit", self.on_setlimit, filters=private_filter))
        app.add_handler(
            CommandHandler("setdefaultlimit", self.on_setdefaultlimit, filters=private_filter)
        )
        app.add_handler(CommandHandler("broadcast", self.on_broadcast, filters=private_filter))
        app.add_handler(CallbackQueryHandler(self.on_lang_callback, pattern=r"^lang:(ar|en)$"))
        app.add_handler(
            CallbackQueryHandler(
                self.on_youtube_callback, pattern=r"^yt:([a-f0-9]+):([a-z0-9]+)$"
            )
        )
        app.add_handler(
            MessageHandler(
                private_filter & filters.TEXT & ~filters.COMMAND,
                self.on_text_message,
            )
        )
        return app

    # ------------------------------------------------------------------
    # Commands
    # ------------------------------------------------------------------

    async def on_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        user = update.effective_user
        msg = update.effective_message
        if not user or not msg:
            return
        lang, _ = await self.db.upsert_user(user.id, user.username, user.first_name)
        await msg.reply_text(
            _to_ptb_md(
                t(
                    lang,
                    "welcome",
                    bot_name=self.settings.bot_name,
                    max_limit=self.settings.max_limit_label,
                )
            ),
            parse_mode=ParseMode.MARKDOWN,
        )

    async def on_help(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        user = update.effective_user
        msg = update.effective_message
        if not user or not msg:
            return
        lang, _ = await self.db.upsert_user(user.id, user.username, user.first_name)
        await msg.reply_text(
            _to_ptb_md(t(lang, "help", bot_name=self.settings.bot_name)),
            parse_mode=ParseMode.MARKDOWN,
        )

    async def on_lang(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        user = update.effective_user
        msg = update.effective_message
        if not user or not msg:
            return
        lang, _ = await self.db.upsert_user(user.id, user.username, user.first_name)
        keyboard = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton("🇸🇦 العربية", callback_data="lang:ar"),
                    InlineKeyboardButton("🇬🇧 English", callback_data="lang:en"),
                ]
            ]
        )
        await msg.reply_text(
            _to_ptb_md(t(lang, "choose_lang")),
            reply_markup=keyboard,
            parse_mode=ParseMode.MARKDOWN,
        )

    async def on_myid(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        user = update.effective_user
        msg = update.effective_message
        if not user or not msg:
            return
        lang, _ = await self.db.upsert_user(user.id, user.username, user.first_name)
        await msg.reply_text(
            _to_ptb_md(t(lang, "my_id", user_id=user.id)),
            parse_mode=ParseMode.MARKDOWN,
        )

    async def on_quota(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        user = update.effective_user
        msg = update.effective_message
        if not user or not msg:
            return
        lang, _ = await self.db.upsert_user(user.id, user.username, user.first_name)
        q = await self.db.get_user_quota_status(user.id)
        unlimited = t(lang, "quota_unlimited")
        await msg.reply_text(
            _to_ptb_md(
                t(
                    lang,
                    "quota_status",
                    used_videos=q.used_videos_24h,
                    video_limit=str(q.video_limit) if q.video_limit > 0 else unlimited,
                    used_mb=q.used_mb_24h,
                    mb_limit=f"{q.mb_limit} MB" if q.mb_limit > 0 else unlimited,
                )
            ),
            parse_mode=ParseMode.MARKDOWN,
        )

    async def on_lang_callback(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        query = update.callback_query
        user = update.effective_user
        if not query or not user or not query.data:
            return
        new_lang = query.data.split(":", 1)[1]
        await self.db.set_user_language(user.id, new_lang)
        await query.answer()
        await query.edit_message_text(
            _to_ptb_md(t(new_lang, "lang_updated")),
            parse_mode=ParseMode.MARKDOWN,
        )

    # ------------------------------------------------------------------
    # Admin Commands
    # ------------------------------------------------------------------

    async def on_stats(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        user = update.effective_user
        msg = update.effective_message
        if not user or not msg:
            return
        lang = await self.db.get_user_language(user.id)
        if user.id not in self.settings.admin_ids:
            await msg.reply_text(_to_ptb_md(t(lang, "admin_only")), parse_mode=ParseMode.MARKDOWN)
            return

        snap = await self.db.get_stats()
        platform_lines = (
            "\n".join(
                f"• {name.capitalize()}: *{count}*" for name, count in snap.by_platform.items()
            )
            if snap.by_platform
            else "• —"
        )
        await msg.reply_text(
            _to_ptb_md(
                t(
                    lang,
                    "stats_header",
                    bot_name=self.settings.bot_name,
                    total_users=snap.total_users,
                    users_24h=snap.users_24h,
                    total_downloads=snap.total_downloads,
                    downloads_24h=snap.downloads_24h,
                    failed_downloads=snap.failed_downloads,
                    active_jobs=self.rate_limiter.active_jobs,
                    by_platform=platform_lines,
                )
            ),
            parse_mode=ParseMode.MARKDOWN,
        )

    async def on_users(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        user = update.effective_user
        msg = update.effective_message
        if not user or not msg:
            return
        lang = await self.db.get_user_language(user.id)
        if user.id not in self.settings.admin_ids:
            await msg.reply_text(_to_ptb_md(t(lang, "admin_only")), parse_mode=ParseMode.MARKDOWN)
            return

        page_size = 20
        page = 1
        if context.args and context.args[0].isdigit():
            page = max(1, int(context.args[0]))

        items, total_users = await self.db.get_users_download_summary(
            limit=page_size, offset=(page - 1) * page_size
        )
        if total_users == 0:
            await msg.reply_text(_to_ptb_md(t(lang, "users_empty")), parse_mode=ParseMode.MARKDOWN)
            return

        total_pages = max(1, (total_users + page_size - 1) // page_size)
        if page > total_pages:
            page = total_pages
            items, total_users = await self.db.get_users_download_summary(
                limit=page_size, offset=(page - 1) * page_size
            )

        lines: List[str] = []
        start_idx = (page - 1) * page_size + 1
        for idx, u in enumerate(items, start=start_idx):
            name = self._clean_md(u.first_name) or "User"
            uname = f"(`@{u.username}`)" if u.username else ""
            lines.append(
                f"{idx}. {name} {uname} `{u.user_id}` — 📥 *{u.success_count}* (❌ {u.failed_count}) | 💾 {format_size(u.total_bytes)}"
            )

        next_page = page + 1 if page < total_pages else 1
        await msg.reply_text(
            _to_ptb_md(
                t(
                    lang,
                    "users_header",
                    page=page,
                    total_pages=total_pages,
                    total_users=total_users,
                    lines="\n".join(lines),
                    next_page=next_page,
                )
            ),
            parse_mode=ParseMode.MARKDOWN,
        )

    async def on_user_detail(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        user = update.effective_user
        msg = update.effective_message
        if not user or not msg:
            return
        lang = await self.db.get_user_language(user.id)
        if user.id not in self.settings.admin_ids:
            await msg.reply_text(_to_ptb_md(t(lang, "admin_only")), parse_mode=ParseMode.MARKDOWN)
            return

        if not context.args or not context.args[0].isdigit():
            await msg.reply_text(_to_ptb_md(t(lang, "user_usage")), parse_mode=ParseMode.MARKDOWN)
            return

        target_id = int(context.args[0])
        detail = await self.db.get_user_detail(target_id)
        if not detail:
            await msg.reply_text(
                _to_ptb_md(t(lang, "user_not_found", user_id=target_id)),
                parse_mode=ParseMode.MARKDOWN,
            )
            return

        s = detail.summary
        by_platform = (
            "\n".join(f"• {p.capitalize()}: *{c}*" for p, c in detail.by_platform.items())
            if detail.by_platform
            else "• —"
        )
        if detail.recent_downloads:
            recent_lines = []
            for r in detail.recent_downloads:
                icon = "✅" if r["status"] == "success" else "❌"
                q_lbl = f" ({r['quality']})" if r.get("quality") else ""
                sz = f" — {format_size(int(r['file_size_bytes'] or 0))}" if r.get("file_size_bytes") else ""
                title_part = f" | {self._clean_md(str(r['title']))[:60]}" if r.get("title") else ""
                recent_lines.append(
                    f"{icon} {str(r['platform']).capitalize()}{q_lbl}{sz}{title_part}\n   {r['url']}"
                )
            recent_str = "\n".join(recent_lines)
        else:
            recent_str = "• —"

        q = detail.quota
        unlimited = t(lang, "quota_unlimited")
        await self._reply_safe_md(
            msg,
            t(
                lang,
                "user_detail",
                name=self._clean_md(s.first_name) or "User",
                username=f"(`@{s.username}`)" if s.username else "",
                user_id=s.user_id,
                lang=s.language,
                success=s.success_count,
                failed=s.failed_count,
                total_size=format_size(s.total_bytes),
                quota_mode=t(lang, "quota_mode_custom" if q.is_custom else "quota_mode_default"),
                used_videos=q.used_videos_24h,
                video_limit=str(q.video_limit) if q.video_limit > 0 else unlimited,
                used_mb=q.used_mb_24h,
                mb_limit=str(q.mb_limit) if q.mb_limit > 0 else unlimited,
                by_platform=by_platform,
                recent=recent_str,
            ),
            disable_web_page_preview=True,
        )

    async def on_history(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        user = update.effective_user
        msg = update.effective_message
        if not user or not msg:
            return
        lang = await self.db.get_user_language(user.id)
        if user.id not in self.settings.admin_ids:
            await msg.reply_text(_to_ptb_md(t(lang, "admin_only")), parse_mode=ParseMode.MARKDOWN)
            return

        args = context.args or []
        target_uid: Optional[int] = None
        page = 1

        if len(args) >= 1:
            if args[0].lower() == "all":
                target_uid = None
                if len(args) >= 2 and args[1].isdigit():
                    page = max(1, int(args[1]))
            elif args[0].isdigit():
                target_uid = int(args[0])
                if len(args) >= 2 and args[1].isdigit():
                    page = max(1, int(args[1]))

        page_size = 10
        items, total = await self.db.get_download_history(
            user_id=target_uid, limit=page_size, offset=(page - 1) * page_size
        )
        if total == 0:
            await msg.reply_text(_to_ptb_md(t(lang, "history_empty")), parse_mode=ParseMode.MARKDOWN)
            return

        total_pages = max(1, (total + page_size - 1) // page_size)
        if page > total_pages:
            page = total_pages
            items, total = await self.db.get_download_history(
                user_id=target_uid, limit=page_size, offset=(page - 1) * page_size
            )

        lines: List[str] = []
        start_idx = (page - 1) * page_size + 1
        for idx, it in enumerate(items, start=start_idx):
            icon = "✅" if it.status == "success" else "❌"
            ts = datetime.datetime.fromtimestamp(it.created_at).strftime("%Y-%m-%d %H:%M")
            q_lbl = f" ({it.quality})" if it.quality else ""
            sz = f" • {format_size(it.file_size_bytes)}" if it.file_size_bytes else ""
            title_line = f"\n   🎬 {self._clean_md(it.title)[:80]}" if it.title else ""
            who = ""
            if target_uid is None:
                uname = f" `@{it.username}`" if it.username else ""
                who = f" | 👤 {self._clean_md(it.first_name) or 'User'}{uname} (`{it.user_id}`)"
            lines.append(
                f"{idx}. {icon} *{it.platform.capitalize()}*{q_lbl}{sz} • `{ts}`{who}{title_line}\n   🔗 {it.url}"
            )

        next_page = page + 1 if page < total_pages else 1
        if target_uid is not None:
            text = t(
                lang,
                "history_user_header",
                user_id=target_uid,
                page=page,
                total_pages=total_pages,
                total=total,
                lines="\n\n".join(lines),
                next_page=next_page,
            )
        else:
            text = t(
                lang,
                "history_all_header",
                page=page,
                total_pages=total_pages,
                total=total,
                lines="\n\n".join(lines),
                next_page=next_page,
            )

        await self._reply_safe_md(msg, text, disable_web_page_preview=True)

    async def on_setlimit(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        user = update.effective_user
        msg = update.effective_message
        if not user or not msg:
            return
        lang = await self.db.get_user_language(user.id)
        if user.id not in self.settings.admin_ids:
            await msg.reply_text(_to_ptb_md(t(lang, "admin_only")), parse_mode=ParseMode.MARKDOWN)
            return

        args = context.args or []
        if len(args) == 2 and args[0].isdigit() and args[1].lower() == "reset":
            target_id = int(args[0])
            await self.db.set_user_quota(target_id, None, None)
            await msg.reply_text(
                _to_ptb_md(t(lang, "setlimit_reset", user_id=target_id)),
                parse_mode=ParseMode.MARKDOWN,
            )
            return

        if len(args) != 3 or not all(a.isdigit() for a in args):
            await msg.reply_text(
                _to_ptb_md(t(lang, "setlimit_usage")), parse_mode=ParseMode.MARKDOWN
            )
            return

        target_id, vid_limit, mb_limit = int(args[0]), int(args[1]), int(args[2])
        await self.db.set_user_quota(target_id, vid_limit, mb_limit)
        unlimited = t(lang, "quota_unlimited")
        await msg.reply_text(
            _to_ptb_md(
                t(
                    lang,
                    "setlimit_updated",
                    user_id=target_id,
                    video_limit=str(vid_limit) if vid_limit > 0 else unlimited,
                    mb_limit=f"{mb_limit} MB" if mb_limit > 0 else unlimited,
                )
            ),
            parse_mode=ParseMode.MARKDOWN,
        )

    async def on_setdefaultlimit(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        user = update.effective_user
        msg = update.effective_message
        if not user or not msg:
            return
        lang = await self.db.get_user_language(user.id)
        if user.id not in self.settings.admin_ids:
            await msg.reply_text(_to_ptb_md(t(lang, "admin_only")), parse_mode=ParseMode.MARKDOWN)
            return

        unlimited = t(lang, "quota_unlimited")
        args = context.args or []
        if len(args) != 2 or not all(a.isdigit() for a in args):
            cur_v, cur_mb = await self.db.get_default_quotas()
            await msg.reply_text(
                _to_ptb_md(
                    t(
                        lang,
                        "setdefaultlimit_usage",
                        video_limit=str(cur_v) if cur_v > 0 else unlimited,
                        mb_limit=f"{cur_mb} MB" if cur_mb > 0 else unlimited,
                    )
                ),
                parse_mode=ParseMode.MARKDOWN,
            )
            return

        vid_limit, mb_limit = int(args[0]), int(args[1])
        await self.db.set_default_quotas(vid_limit, mb_limit)
        await msg.reply_text(
            _to_ptb_md(
                t(
                    lang,
                    "setdefaultlimit_updated",
                    video_limit=str(vid_limit) if vid_limit > 0 else unlimited,
                    mb_limit=f"{mb_limit} MB" if mb_limit > 0 else unlimited,
                )
            ),
            parse_mode=ParseMode.MARKDOWN,
        )

    async def on_broadcast(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        user = update.effective_user
        msg = update.effective_message
        if not user or not msg:
            return
        lang = await self.db.get_user_language(user.id)
        if user.id not in self.settings.admin_ids:
            await msg.reply_text(_to_ptb_md(t(lang, "admin_only")), parse_mode=ParseMode.MARKDOWN)
            return

        broadcast_text = " ".join(context.args).strip() if context.args else ""
        reply_msg = msg.reply_to_message

        if not broadcast_text and not reply_msg:
            await msg.reply_text(
                _to_ptb_md(t(lang, "broadcast_usage")), parse_mode=ParseMode.MARKDOWN
            )
            return

        user_ids = await self.db.get_all_user_ids()
        status_msg = await msg.reply_text(
            _to_ptb_md(t(lang, "broadcast_started", count=len(user_ids))),
            parse_mode=ParseMode.MARKDOWN,
        )

        sent = 0
        failed = 0
        for uid in user_ids:
            try:
                if reply_msg is not None:
                    await reply_msg.copy(chat_id=uid)
                else:
                    await context.bot.send_message(chat_id=uid, text=broadcast_text)
                sent += 1
            except RetryAfter as ra:
                await asyncio.sleep(float(ra.retry_after) + 1.0)
                try:
                    if reply_msg is not None:
                        await reply_msg.copy(chat_id=uid)
                    else:
                        await context.bot.send_message(chat_id=uid, text=broadcast_text)
                    sent += 1
                except Exception:
                    failed += 1
            except Exception:
                failed += 1
            await asyncio.sleep(0.05)

        await status_msg.edit_text(
            _to_ptb_md(t(lang, "broadcast_done", sent=sent, failed=failed)),
            parse_mode=ParseMode.MARKDOWN,
        )

    # ------------------------------------------------------------------
    # Link Messages & Callbacks
    # ------------------------------------------------------------------

    async def on_text_message(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        user = update.effective_user
        msg = update.effective_message
        if not user or not msg or not msg.text:
            return
        if update.effective_chat and update.effective_chat.type != ChatType.PRIVATE:
            return

        lang, _ = await self.db.upsert_user(user.id, user.username, user.first_name)
        detected = extract_supported_link(msg.text)
        if not detected:
            await msg.reply_text(
                _to_ptb_md(t(lang, "unsupported_link")), parse_mode=ParseMode.MARKDOWN
            )
            return

        is_admin = user.id in self.settings.admin_ids
        if not is_admin and await self.db.is_bot_paused():
            await msg.reply_text(
                _to_ptb_md(t(lang, "bot_paused")), parse_mode=ParseMode.MARKDOWN
            )
            return

        if self.rate_limiter.is_user_busy(user.id):
            await msg.reply_text(
                _to_ptb_md(t(lang, "already_running")), parse_mode=ParseMode.MARKDOWN
            )
            return

        allowed, retry_after = self.rate_limiter.check_rate_limit(
            user.id, bypass=is_admin
        )
        if not allowed:
            await msg.reply_text(
                _to_ptb_md(t(lang, "rate_limited", seconds=retry_after)),
                parse_mode=ParseMode.MARKDOWN,
            )
            return

        if not is_admin:
            quota = await self.db.get_user_quota_status(user.id)
            if quota.video_exceeded:
                await msg.reply_text(
                    _to_ptb_md(
                        t(
                            lang,
                            "quota_video_exceeded",
                            used=quota.used_videos_24h,
                            limit=quota.video_limit,
                        )
                    ),
                    parse_mode=ParseMode.MARKDOWN,
                )
                return
            if quota.mb_exceeded:
                await msg.reply_text(
                    _to_ptb_md(
                        t(
                            lang,
                            "quota_mb_exceeded",
                            used_mb=quota.used_mb_24h,
                            limit_mb=quota.mb_limit,
                        )
                    ),
                    parse_mode=ParseMode.MARKDOWN,
                )
                return

        if detected.platform == Platform.YOUTUBE:
            await self._handle_youtube_link(msg, user.id, detected.url, lang)
        else:
            await self._handle_direct_link(
                msg, context, user.id, detected.platform, detected.url, lang
            )

    async def _handle_youtube_link(self, msg, user_id: int, url: str, lang: str) -> None:
        status_msg = await msg.reply_text(
            _to_ptb_md(t(lang, "fetching_info")), parse_mode=ParseMode.MARKDOWN
        )
        try:
            info = await self.downloader.inspect_youtube(url)
        except Exception as exc:
            logger.exception("YouTube inspect failed for %s", url)
            await self.db.log_download(
                user_id=user_id,
                platform=Platform.YOUTUBE.value,
                url=url,
                media_type="video",
                status="failed",
                error=str(exc),
            )
            await status_msg.edit_text(
                _to_ptb_md(
                    t(
                        lang,
                        "download_failed",
                        platform=Platform.YOUTUBE.display_name,
                        error=self._short_error(exc),
                    )
                ),
                parse_mode=ParseMode.MARKDOWN,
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
            await status_msg.edit_text(
                _to_ptb_md(
                    t(
                        lang,
                        "video_too_large_for_limit",
                        title=self._clean_md(info.title),
                        meta=meta_line,
                        min_mb=info.min_video_mb or self.settings.effective_max_file_size_mb,
                        max_mb=self.settings.effective_max_file_size_mb,
                    )
                ),
                parse_mode=ParseMode.MARKDOWN,
            )
            await self.db.log_download(
                user_id=user_id,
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
            user_id=user_id,
            url=url,
            title=info.title,
            expires_at=time.monotonic() + SELECTION_TTL_SECONDS,
        )

        rows: List[List[InlineKeyboardButton]] = []
        row: List[InlineKeyboardButton] = []
        for q in info.qualities:
            row.append(InlineKeyboardButton(q.label, callback_data=f"yt:{token}:{q.code}"))
            if len(row) == 2:
                rows.append(row)
                row = []
        if row:
            rows.append(row)

        if info.audio_fits:
            rows.append(
                [InlineKeyboardButton(t(lang, "btn_audio_mp3"), callback_data=f"yt:{token}:mp3")]
            )
        rows.append(
            [InlineKeyboardButton(t(lang, "btn_cancel"), callback_data=f"yt:{token}:cancel")]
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

        await status_msg.edit_text(
            _to_ptb_md(prompt_text),
            reply_markup=InlineKeyboardMarkup(rows),
            parse_mode=ParseMode.MARKDOWN,
        )

    async def on_youtube_callback(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        query = update.callback_query
        user = update.effective_user
        if not query or not user or not query.data or not query.message:
            return

        _, token, choice = query.data.split(":", 2)
        lang = await self.db.get_user_language(user.id)

        self._prune_expired_selections()
        pending = self._pending_yt.get(token)
        if not pending or pending.user_id != user.id:
            await query.answer(t(lang, "expired_selection"), show_alert=True)
            return

        if choice == "cancel":
            self._pending_yt.pop(token, None)
            await query.answer()
            await query.edit_message_text(
                _to_ptb_md(t(lang, "cancelled")), parse_mode=ParseMode.MARKDOWN
            )
            return

        if self.rate_limiter.is_user_busy(user.id):
            await query.answer(t(lang, "already_running"), show_alert=True)
            return

        self._pending_yt.pop(token, None)
        await query.answer()

        status_msg = query.message
        if self.rate_limiter.would_queue():
            await status_msg.edit_text(
                _to_ptb_md(t(lang, "queued")), parse_mode=ParseMode.MARKDOWN
            )

        async with self.rate_limiter.acquire_job(user.id):
            await self._execute_download_and_send(
                bot=context.bot,
                chat_id=status_msg.chat_id,
                user_id=user.id,
                platform=Platform.YOUTUBE,
                url=pending.url,
                status_msg=status_msg,
                lang=lang,
                youtube_quality=choice,
            )

    async def _handle_direct_link(
        self,
        msg,
        context: ContextTypes.DEFAULT_TYPE,
        user_id: int,
        platform: Platform,
        url: str,
        lang: str,
    ) -> None:
        initial_text = (
            t(lang, "queued")
            if self.rate_limiter.would_queue()
            else t(lang, "downloading", platform=platform.display_name, progress="")
        )
        status_msg = await msg.reply_text(
            _to_ptb_md(initial_text), parse_mode=ParseMode.MARKDOWN
        )

        async with self.rate_limiter.acquire_job(user_id):
            await self._execute_download_and_send(
                bot=context.bot,
                chat_id=msg.chat_id,
                user_id=user_id,
                platform=platform,
                url=url,
                status_msg=status_msg,
                lang=lang,
                youtube_quality=None,
            )

    async def _execute_download_and_send(
        self,
        bot,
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
            lambda txt: status_msg.edit_text(_to_ptb_md(txt), parse_mode=ParseMode.MARKDOWN),
            min_interval=2.5,
        )

        def on_download_progress(done: int, total: int) -> None:
            bar = build_progress_bar(done, total)
            text = t(lang, "downloading", platform=platform.display_name, progress=bar)
            loop.call_soon_threadsafe(asyncio.create_task, updater.update(text))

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
                await status_msg.edit_text(
                    _to_ptb_md(t(lang, "no_media_found")), parse_mode=ParseMode.MARKDOWN
                )
                await self.db.log_download(
                    user_id=user_id,
                    platform=platform.value,
                    url=url,
                    media_type="unknown",
                    status="failed",
                    error="No media found",
                )
                return

            max_mb = self.settings.effective_max_file_size_mb
            max_bytes = max_mb * 1024 * 1024
            for item in result.items:
                sz = item.path.stat().st_size
                if sz > max_bytes:
                    await status_msg.edit_text(
                        _to_ptb_md(
                            t(
                                lang,
                                "file_too_large",
                                size_mb=sz / (1024 * 1024),
                                max_mb=max_mb,
                            )
                        ),
                        parse_mode=ParseMode.MARKDOWN,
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
                        await status_msg.edit_text(
                            _to_ptb_md(
                                t(
                                    lang,
                                    "quota_file_exceeds_remaining",
                                    file_mb=total_mb,
                                    remaining_mb=remaining_mb,
                                )
                            ),
                            parse_mode=ParseMode.MARKDOWN,
                        )
                        return

            await updater.update(t(lang, "uploading", progress=""), force=True)
            caption = self._build_caption(result.title, lang)

            if len(result.items) == 1:
                item = result.items[0]
                await self._send_single_item(bot, chat_id, item, caption)
                logged_type = item.media_type
            else:
                await self._send_album(bot, chat_id, result, caption)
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
                await status_msg.edit_text(
                    _to_ptb_md(
                        t(
                            lang,
                            "file_too_large",
                            size_mb=size_mb,
                            max_mb=self.settings.effective_max_file_size_mb,
                        )
                    ),
                    parse_mode=ParseMode.MARKDOWN,
                )
            else:
                await status_msg.edit_text(
                    _to_ptb_md(
                        t(
                            lang,
                            "download_failed",
                            platform=platform.display_name,
                            error=self._short_error(exc),
                        )
                    ),
                    parse_mode=ParseMode.MARKDOWN,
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
            await status_msg.edit_text(
                _to_ptb_md(
                    t(
                        lang,
                        "download_failed",
                        platform=platform.display_name,
                        error=self._short_error(exc),
                    )
                ),
                parse_mode=ParseMode.MARKDOWN,
            )
        finally:
            if result is not None:
                result.cleanup()

    async def _send_single_item(self, bot, chat_id: int, item, caption: str) -> None:
        thumb_fh = (
            item.thumb_path.open("rb")
            if item.thumb_path and item.thumb_path.exists()
            else None
        )
        try:
            if item.media_type == "video":
                await bot.send_chat_action(chat_id=chat_id, action=ChatAction.UPLOAD_VIDEO)
                with item.path.open("rb") as vid_fh:
                    await bot.send_video(
                        chat_id=chat_id,
                        video=vid_fh,
                        caption=caption,
                        duration=item.duration or None,
                        width=item.width or None,
                        height=item.height or None,
                        thumbnail=thumb_fh,
                        supports_streaming=True,
                    )
            elif item.media_type == "audio":
                await bot.send_chat_action(chat_id=chat_id, action=ChatAction.UPLOAD_VOICE)
                with item.path.open("rb") as aud_fh:
                    await bot.send_audio(
                        chat_id=chat_id,
                        audio=aud_fh,
                        caption=caption,
                        duration=item.duration or None,
                        title=item.title[:100] if item.title else "Audio",
                        performer=item.performer[:100] if item.performer else self.settings.bot_name,
                        thumbnail=thumb_fh,
                    )
            else:
                await bot.send_chat_action(chat_id=chat_id, action=ChatAction.UPLOAD_PHOTO)
                with item.path.open("rb") as img_fh:
                    await bot.send_photo(chat_id=chat_id, photo=img_fh, caption=caption)
        finally:
            if thumb_fh is not None:
                thumb_fh.close()

    async def _send_album(
        self, bot, chat_id: int, result: DownloadResult, caption: str
    ) -> None:
        await bot.send_chat_action(chat_id=chat_id, action=ChatAction.UPLOAD_VIDEO)
        handles = []
        media = []
        try:
            for idx, item in enumerate(result.items):
                fh = item.path.open("rb")
                handles.append(fh)
                item_caption = caption if idx == 0 else None
                if item.media_type == "video":
                    media.append(
                        InputMediaVideo(
                            media=fh,
                            caption=item_caption,
                            width=item.width or None,
                            height=item.height or None,
                            duration=item.duration or None,
                            supports_streaming=True,
                        )
                    )
                else:
                    media.append(InputMediaPhoto(media=fh, caption=item_caption))
            await bot.send_media_group(chat_id=chat_id, media=media)
        finally:
            for fh in handles:
                fh.close()

    def _build_caption(self, title: str, lang: str) -> str:
        footer = t(lang, "caption_footer", bot_name=self.settings.bot_name)
        clean_title = title.strip()
        if not clean_title:
            return footer
        if len(clean_title) > 900:
            clean_title = clean_title[:899] + "…"
        return f"{clean_title}\n\n{footer}"

    @staticmethod
    async def _reply_safe_md(
        msg, text: str, disable_web_page_preview: bool = False
    ) -> None:
        formatted = _to_ptb_md(text)
        try:
            await msg.reply_text(
                formatted,
                parse_mode=ParseMode.MARKDOWN,
                disable_web_page_preview=disable_web_page_preview,
            )
        except BadRequest:
            plain = text.replace("**", "").replace("`", "")
            await msg.reply_text(
                plain,
                disable_web_page_preview=disable_web_page_preview,
            )

    @staticmethod
    def _clean_md(text: str) -> str:
        return text.replace("`", "'").replace("*", "").replace("_", " ").strip()

    @staticmethod
    def _short_error(exc: Exception) -> str:
        raw = str(exc).strip().splitlines()[0] if str(exc).strip() else exc.__class__.__name__
        return raw.replace("`", "'").replace("*", "").replace("_", " ")[:180]

    def _prune_expired_selections(self) -> None:
        now = time.monotonic()
        expired = [k for k, v in self._pending_yt.items() if v.expires_at <= now]
        for k in expired:
            self._pending_yt.pop(k, None)


async def run_bot_api(
    settings: Settings,
    db: Database,
    rate_limiter: RateLimiter,
    downloader: MediaDownloader,
    bridge: Optional[BotRuntimeBridge] = None,
) -> None:
    runner = BotApiRunner(settings, db, rate_limiter, downloader)
    app = runner.build_application()

    await app.initialize()
    try:
        await app.bot.set_my_commands(
            [
                BotCommand("start", "بدء استخدام البوت / Start bot"),
                BotCommand("help", "طريقة الاستخدام / Help"),
                BotCommand("lang", "تغيير اللغة / Switch language"),
                BotCommand("quota", "حصتك اليومية / Daily quota"),
                BotCommand("myid", "رقم حسابك / Your User ID"),
            ]
        )
    except Exception as exc:
        logger.warning("Could not register bot commands menu: %s", exc)

    me = await app.bot.get_me()
    if bridge is not None:
        bridge.bot_username = me.username or ""

        async def _api_broadcast(text: str) -> tuple[int, int]:
            user_ids = await db.get_all_user_ids()
            sent = 0
            failed = 0
            for uid in user_ids:
                try:
                    await app.bot.send_message(chat_id=uid, text=text)
                    sent += 1
                except RetryAfter as ra:
                    await asyncio.sleep(float(ra.retry_after) + 1.0)
                    try:
                        await app.bot.send_message(chat_id=uid, text=text)
                        sent += 1
                    except Exception:
                        failed += 1
                except Exception:
                    failed += 1
                await asyncio.sleep(0.05)
            return sent, failed

        bridge.broadcast_fn = _api_broadcast

        async def _api_send_user_msg(user_id: int, text: str) -> bool:
            try:
                await app.bot.send_message(chat_id=user_id, text=text)
                return True
            except Exception:
                return False

        bridge.send_user_msg_fn = _api_send_user_msg

    logger.info(
        "%s is running in Bot API mode (max %s) as @%s (id=%s)",
        settings.bot_name,
        settings.max_limit_label,
        me.username,
        me.id,
    )
    logger.info(
        "Tip: Add API_ID and API_HASH to .env anytime to automatically unlock 2GB MTProto uploads."
    )

    await app.start()
    assert app.updater is not None
    await app.updater.start_polling(drop_pending_updates=True)

    stop_event = asyncio.Event()
    try:
        await stop_event.wait()
    except (KeyboardInterrupt, asyncio.CancelledError):
        pass
    finally:
        logger.info("Shutting down %s...", settings.bot_name)
        await app.updater.stop()
        await app.stop()
        await app.shutdown()
