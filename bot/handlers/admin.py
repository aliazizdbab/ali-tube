from __future__ import annotations

import asyncio
import datetime
import logging
from typing import Optional

from telethon import TelegramClient, events
from telethon.errors import FloodWaitError

from bot.config import Settings
from bot.database import Database
from bot.i18n import t
from bot.rate_limiter import RateLimiter
from bot.services.progress import format_size

logger = logging.getLogger(__name__)


class AdminHandlers:
    def __init__(
        self,
        client: TelegramClient,
        settings: Settings,
        db: Database,
        rate_limiter: RateLimiter,
    ) -> None:
        self.client = client
        self.settings = settings
        self.db = db
        self.rate_limiter = rate_limiter

    def register(self) -> None:
        self.client.add_event_handler(
            self.on_stats,
            events.NewMessage(pattern=r"^/stats(?:@\w+)?(?:\s|$)", func=lambda e: e.is_private),
        )
        self.client.add_event_handler(
            self.on_users,
            events.NewMessage(pattern=r"^/users(?:@\w+)?(?:\s+(\d+))?$", func=lambda e: e.is_private),
        )
        self.client.add_event_handler(
            self.on_user_detail,
            events.NewMessage(pattern=r"^/user(?:@\w+)?(?:\s+(\d+))?$", func=lambda e: e.is_private),
        )
        self.client.add_event_handler(
            self.on_history,
            events.NewMessage(pattern=r"^/history(?:@\w+)?(?:\s+([\s\S]+))?$", func=lambda e: e.is_private),
        )
        self.client.add_event_handler(
            self.on_setlimit,
            events.NewMessage(pattern=r"^/setlimit(?:@\w+)?(?:\s+([\s\S]+))?$", func=lambda e: e.is_private),
        )
        self.client.add_event_handler(
            self.on_setdefaultlimit,
            events.NewMessage(pattern=r"^/setdefaultlimit(?:@\w+)?(?:\s+([\s\S]+))?$", func=lambda e: e.is_private),
        )
        self.client.add_event_handler(
            self.on_broadcast,
            events.NewMessage(pattern=r"^/broadcast(?:@\w+)?(?:\s+([\s\S]+))?$", func=lambda e: e.is_private),
        )

    def _is_admin(self, user_id: int) -> bool:
        return user_id in self.settings.admin_ids

    async def on_stats(self, event: events.NewMessage.Event) -> None:
        lang = await self.db.get_user_language(event.sender_id)
        if not self._is_admin(event.sender_id):
            await event.reply(t(lang, "admin_only"), parse_mode="md")
            return

        snap = await self.db.get_stats()
        if snap.by_platform:
            platform_lines = "\n".join(
                f"• {name.capitalize()}: **{count}**"
                for name, count in snap.by_platform.items()
            )
        else:
            platform_lines = "• —"

        await event.reply(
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
            ),
            parse_mode="md",
        )

    async def on_users(self, event: events.NewMessage.Event) -> None:
        lang = await self.db.get_user_language(event.sender_id)
        if not self._is_admin(event.sender_id):
            await event.reply(t(lang, "admin_only"), parse_mode="md")
            return

        page_size = 20
        page_arg = event.pattern_match.group(1)
        page = max(1, int(page_arg)) if page_arg else 1

        items, total_users = await self.db.get_users_download_summary(
            limit=page_size, offset=(page - 1) * page_size
        )
        if total_users == 0:
            await event.reply(t(lang, "users_empty"), parse_mode="md")
            return

        total_pages = max(1, (total_users + page_size - 1) // page_size)
        if page > total_pages:
            page = total_pages
            items, total_users = await self.db.get_users_download_summary(
                limit=page_size, offset=(page - 1) * page_size
            )

        lines = []
        start_idx = (page - 1) * page_size + 1
        for idx, u in enumerate(items, start=start_idx):
            name = (u.first_name or "User").replace("*", "").replace("`", "'")
            uname = f"(@{u.username})" if u.username else ""
            lines.append(
                f"{idx}. {name} {uname} `{u.user_id}` — 📥 **{u.success_count}** (❌ {u.failed_count}) | 💾 {format_size(u.total_bytes)}"
            )

        next_page = page + 1 if page < total_pages else 1
        await event.reply(
            t(
                lang,
                "users_header",
                page=page,
                total_pages=total_pages,
                total_users=total_users,
                lines="\n".join(lines),
                next_page=next_page,
            ),
            parse_mode="md",
        )

    async def on_user_detail(self, event: events.NewMessage.Event) -> None:
        lang = await self.db.get_user_language(event.sender_id)
        if not self._is_admin(event.sender_id):
            await event.reply(t(lang, "admin_only"), parse_mode="md")
            return

        id_arg = event.pattern_match.group(1)
        if not id_arg:
            await event.reply(t(lang, "user_usage"), parse_mode="md")
            return

        target_id = int(id_arg)
        detail = await self.db.get_user_detail(target_id)
        if not detail:
            await event.reply(t(lang, "user_not_found", user_id=target_id), parse_mode="md")
            return

        s = detail.summary
        by_platform = (
            "\n".join(f"• {p.capitalize()}: **{c}**" for p, c in detail.by_platform.items())
            if detail.by_platform
            else "• —"
        )
        if detail.recent_downloads:
            recent_lines = []
            for r in detail.recent_downloads:
                icon = "✅" if r["status"] == "success" else "❌"
                q_lbl = f" ({r['quality']})" if r.get("quality") else ""
                sz = f" — {format_size(int(r['file_size_bytes'] or 0))}" if r.get("file_size_bytes") else ""
                title_part = f" | {str(r['title']).replace('*', '').replace('`', '')[:60]}" if r.get("title") else ""
                recent_lines.append(
                    f"{icon} {str(r['platform']).capitalize()}{q_lbl}{sz}{title_part}\n   {r['url']}"
                )
            recent_str = "\n".join(recent_lines)
        else:
            recent_str = "• —"

        q = detail.quota
        unlimited = t(lang, "quota_unlimited")
        await event.reply(
            t(
                lang,
                "user_detail",
                name=(s.first_name or "User").replace("*", "").replace("`", "'"),
                username=f"(@{s.username})" if s.username else "",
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
            parse_mode="md",
            link_preview=False,
        )

    async def on_history(self, event: events.NewMessage.Event) -> None:
        lang = await self.db.get_user_language(event.sender_id)
        if not self._is_admin(event.sender_id):
            await event.reply(t(lang, "admin_only"), parse_mode="md")
            return

        raw = (event.pattern_match.group(1) or "").strip()
        args = raw.split()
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
            await event.reply(t(lang, "history_empty"), parse_mode="md")
            return

        total_pages = max(1, (total + page_size - 1) // page_size)
        if page > total_pages:
            page = total_pages
            items, total = await self.db.get_download_history(
                user_id=target_uid, limit=page_size, offset=(page - 1) * page_size
            )

        lines = []
        start_idx = (page - 1) * page_size + 1
        for idx, it in enumerate(items, start=start_idx):
            icon = "✅" if it.status == "success" else "❌"
            ts = datetime.datetime.fromtimestamp(it.created_at).strftime("%Y-%m-%d %H:%M")
            q_lbl = f" ({it.quality})" if it.quality else ""
            sz = f" • {format_size(it.file_size_bytes)}" if it.file_size_bytes else ""
            clean_title = it.title.replace("*", "").replace("`", "'")[:80]
            title_line = f"\n   🎬 {clean_title}" if clean_title else ""
            who = ""
            if target_uid is None:
                uname = f" @{it.username}" if it.username else ""
                who = f" | 👤 {(it.first_name or 'User').replace('*', '')}{uname} (`{it.user_id}`)"
            lines.append(
                f"{idx}. {icon} **{it.platform.capitalize()}**{q_lbl}{sz} • `{ts}`{who}{title_line}\n   🔗 {it.url}"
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

        await event.reply(text, parse_mode="md", link_preview=False)

    async def on_setlimit(self, event: events.NewMessage.Event) -> None:
        lang = await self.db.get_user_language(event.sender_id)
        if not self._is_admin(event.sender_id):
            await event.reply(t(lang, "admin_only"), parse_mode="md")
            return

        raw = (event.pattern_match.group(1) or "").strip()
        args = raw.split()
        if len(args) == 2 and args[0].isdigit() and args[1].lower() == "reset":
            target_id = int(args[0])
            await self.db.set_user_quota(target_id, None, None)
            await event.reply(t(lang, "setlimit_reset", user_id=target_id), parse_mode="md")
            return

        if len(args) != 3 or not all(a.isdigit() for a in args):
            await event.reply(t(lang, "setlimit_usage"), parse_mode="md")
            return

        target_id, vid_limit, mb_limit = int(args[0]), int(args[1]), int(args[2])
        await self.db.set_user_quota(target_id, vid_limit, mb_limit)
        unlimited = t(lang, "quota_unlimited")
        await event.reply(
            t(
                lang,
                "setlimit_updated",
                user_id=target_id,
                video_limit=str(vid_limit) if vid_limit > 0 else unlimited,
                mb_limit=f"{mb_limit} MB" if mb_limit > 0 else unlimited,
            ),
            parse_mode="md",
        )

    async def on_setdefaultlimit(self, event: events.NewMessage.Event) -> None:
        lang = await self.db.get_user_language(event.sender_id)
        if not self._is_admin(event.sender_id):
            await event.reply(t(lang, "admin_only"), parse_mode="md")
            return

        unlimited = t(lang, "quota_unlimited")
        raw = (event.pattern_match.group(1) or "").strip()
        args = raw.split()
        if len(args) != 2 or not all(a.isdigit() for a in args):
            cur_v, cur_mb = await self.db.get_default_quotas()
            await event.reply(
                t(
                    lang,
                    "setdefaultlimit_usage",
                    video_limit=str(cur_v) if cur_v > 0 else unlimited,
                    mb_limit=f"{cur_mb} MB" if cur_mb > 0 else unlimited,
                ),
                parse_mode="md",
            )
            return

        vid_limit, mb_limit = int(args[0]), int(args[1])
        await self.db.set_default_quotas(vid_limit, mb_limit)
        await event.reply(
            t(
                lang,
                "setdefaultlimit_updated",
                video_limit=str(vid_limit) if vid_limit > 0 else unlimited,
                mb_limit=f"{mb_limit} MB" if mb_limit > 0 else unlimited,
            ),
            parse_mode="md",
        )

    async def on_broadcast(self, event: events.NewMessage.Event) -> None:
        lang = await self.db.get_user_language(event.sender_id)
        if not self._is_admin(event.sender_id):
            await event.reply(t(lang, "admin_only"), parse_mode="md")
            return

        broadcast_text = (event.pattern_match.group(1) or "").strip()
        reply_msg = await event.get_reply_message() if event.is_reply else None

        if not broadcast_text and not reply_msg:
            await event.reply(t(lang, "broadcast_usage"), parse_mode="md")
            return

        user_ids = await self.db.get_all_user_ids()
        status_msg = await event.reply(
            t(lang, "broadcast_started", count=len(user_ids)),
            parse_mode="md",
        )

        sent = 0
        failed = 0
        for uid in user_ids:
            try:
                if reply_msg is not None:
                    await self.client.send_message(uid, reply_msg)
                else:
                    await self.client.send_message(uid, broadcast_text, parse_mode="md")
                sent += 1
            except FloodWaitError as fw:
                logger.warning("Broadcast FloodWait: sleeping %s seconds", fw.seconds)
                await asyncio.sleep(fw.seconds + 1)
                try:
                    if reply_msg is not None:
                        await self.client.send_message(uid, reply_msg)
                    else:
                        await self.client.send_message(uid, broadcast_text, parse_mode="md")
                    sent += 1
                except Exception:
                    failed += 1
            except Exception:
                failed += 1
            await asyncio.sleep(0.05)

        await status_msg.edit(
            t(lang, "broadcast_done", sent=sent, failed=failed),
            parse_mode="md",
        )
