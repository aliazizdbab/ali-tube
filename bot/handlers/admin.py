from __future__ import annotations

import asyncio
import datetime
import logging
from typing import Optional

from telethon import Button, TelegramClient, events
from telethon.errors import FloodWaitError

from bot.config import Settings
from bot.database import ALL_PLATFORMS, Database
from bot.i18n import t
from bot.rate_limiter import RateLimiter
from bot.services.progress import format_size
from bot.services.tunnel import CloudflareTunnelManager

logger = logging.getLogger(__name__)


class AdminHandlers:
    def __init__(
        self,
        client: TelegramClient,
        settings: Settings,
        db: Database,
        rate_limiter: RateLimiter,
        tunnel: Optional[CloudflareTunnelManager] = None,
    ) -> None:
        self.client = client
        self.settings = settings
        self.db = db
        self.rate_limiter = rate_limiter
        self.tunnel = tunnel

    def register(self) -> None:
        # Interactive /admin dashboard & callbacks
        self.client.add_event_handler(
            self.on_admin_panel,
            events.NewMessage(pattern=r"^/admin(?:@\w+)?(?:\s|$)", func=lambda e: e.is_private),
        )
        self.client.add_event_handler(
            self.on_admin_callback,
            events.CallbackQuery(pattern=rb"^adm:(.+)$"),
        )

        # Stats & User inspection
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

        # Quotas & Content Limits
        self.client.add_event_handler(
            self.on_setlimit,
            events.NewMessage(pattern=r"^/setlimit(?:@\w+)?(?:\s+([\s\S]+))?$", func=lambda e: e.is_private),
        )
        self.client.add_event_handler(
            self.on_setdefaultlimit,
            events.NewMessage(pattern=r"^/setdefaultlimit(?:@\w+)?(?:\s+([\s\S]+))?$", func=lambda e: e.is_private),
        )
        self.client.add_event_handler(
            self.on_setmax,
            events.NewMessage(pattern=r"^/setmax(?:@\w+)?(?:\s+([\s\S]+))?$", func=lambda e: e.is_private),
        )

        # Moderation: Ban / Unban / Approve / Reject
        self.client.add_event_handler(
            self.on_ban,
            events.NewMessage(pattern=r"^/ban(?:@\w+)?(?:\s+([\s\S]+))?$", func=lambda e: e.is_private),
        )
        self.client.add_event_handler(
            self.on_unban,
            events.NewMessage(pattern=r"^/unban(?:@\w+)?(?:\s+(\d+))?$", func=lambda e: e.is_private),
        )
        self.client.add_event_handler(
            self.on_approve,
            events.NewMessage(pattern=r"^/approve(?:@\w+)?(?:\s+(\d+))?$", func=lambda e: e.is_private),
        )
        self.client.add_event_handler(
            self.on_reject,
            events.NewMessage(pattern=r"^/reject(?:@\w+)?(?:\s+(\d+))?$", func=lambda e: e.is_private),
        )

        # Multi-Admin Management (Owner only)
        self.client.add_event_handler(
            self.on_addadmin,
            events.NewMessage(pattern=r"^/addadmin(?:@\w+)?(?:\s+([\s\S]+))?$", func=lambda e: e.is_private),
        )
        self.client.add_event_handler(
            self.on_deladmin,
            events.NewMessage(pattern=r"^/deladmin(?:@\w+)?(?:\s+(\d+))?$", func=lambda e: e.is_private),
        )
        self.client.add_event_handler(
            self.on_admins,
            events.NewMessage(pattern=r"^/admins(?:@\w+)?(?:\s|$)", func=lambda e: e.is_private),
        )

        # Blocked Keywords
        self.client.add_event_handler(
            self.on_blockword,
            events.NewMessage(pattern=r"^/blockword(?:@\w+)?(?:\s+([\s\S]+))?$", func=lambda e: e.is_private),
        )
        self.client.add_event_handler(
            self.on_unblockword,
            events.NewMessage(pattern=r"^/unblockword(?:@\w+)?(?:\s+([\s\S]+))?$", func=lambda e: e.is_private),
        )
        self.client.add_event_handler(
            self.on_blockwords,
            events.NewMessage(pattern=r"^/blockwords(?:@\w+)?(?:\s|$)", func=lambda e: e.is_private),
        )

        # Remote Cloudflare Tunnel, Direct Message & Broadcast
        self.client.add_event_handler(
            self.on_tunnel,
            events.NewMessage(pattern=r"^/tunnel(?:@\w+)?(?:\s+(\w+))?$", func=lambda e: e.is_private),
        )
        self.client.add_event_handler(
            self.on_direct_msg,
            events.NewMessage(pattern=r"^/msg(?:@\w+)?(?:\s+([\s\S]+))?$", func=lambda e: e.is_private),
        )
        self.client.add_event_handler(
            self.on_broadcast,
            events.NewMessage(pattern=r"^/broadcast(?:@\w+)?(?:\s+([\s\S]+))?$", func=lambda e: e.is_private),
        )

    def _is_owner(self, user_id: int) -> bool:
        return user_id in self.settings.admin_ids

    async def _is_admin(self, user_id: int) -> bool:
        return await self.db.is_admin(user_id, self.settings.admin_ids)

    # ------------------------------------------------------------------
    # Interactive /admin Panel
    # ------------------------------------------------------------------

    async def _render_admin_home(self, is_owner: bool) -> tuple[str, list]:
        rt = await self.db.get_runtime_settings()
        snap = await self.db.get_stats()
        enabled_count = sum(1 for v in rt.enabled_platforms.values() if v)
        tun = self.tunnel.get_status() if self.tunnel else None

        status_line = "🔴 متوقف مؤقتاً (صيانة)" if rt.bot_paused else "🟢 يعمل الآن"
        access_line = "🔒 إلزام موافقة المشرف" if rt.approval_required else "🌍 مفتوح للجميع"
        tun_line = f"🟢 يعمل (`{tun.url}`)" if (tun and tun.running and tun.url) else "⚪ متوقف"

        text = (
            f"🛠️ **لوحة تحكم {self.settings.bot_name}**\n\n"
            f"• الحالة: **{status_line}**\n"
            f"• الانضمام: **{access_line}**\n"
            f"• المنصات المفعّلة: **{enabled_count}/5**\n"
            f"• الكاش السريع: **{'مفعّل' if rt.cache_enabled else 'معطّل'}** "
            f"(توفير: **{format_size(snap.cache_saved_bytes)}**)\n"
            f"• نفق Cloudflare: {tun_line}\n"
            f"• المستخدمون: **{snap.total_users}** | بانتظار الموافقة: **{snap.pending_users}** | المحظورون: **{snap.banned_users}**\n"
            f"• التحميلات: **{snap.total_downloads}** | جارية الآن: **{self.rate_limiter.active_jobs}**\n\n"
            "📌 **أوامر سريعة:** `/users` • `/history` • `/ban` • `/setlimit` • `/setmax` • `/blockword` • `/msg` • `/broadcast`"
        )

        buttons = [
            [
                Button.inline(
                    "▶️ استئناف البوت" if rt.bot_paused else "⏸️ إيقاف مؤقت",
                    b"adm:toggle_pause",
                ),
                Button.inline(
                    "🌍 فتح للجميع" if rt.approval_required else "🔒 إلزام الموافقة",
                    b"adm:toggle_approval",
                ),
            ],
            [
                Button.inline(f"📡 المنصات ({enabled_count}/5)", b"adm:plats"),
                Button.inline(
                    f"⏳ طلبات الموافقة ({snap.pending_users})", b"adm:pending"
                ),
            ],
            [
                Button.inline(
                    "⚡ الكاش: مفعّل" if rt.cache_enabled else "⚡ الكاش: معطّل",
                    b"adm:toggle_cache",
                ),
                Button.inline("🧹 تفريغ الكاش", b"adm:clear_cache"),
            ],
            [
                Button.inline("🔔 التنبيهات", b"adm:alerts"),
                Button.inline("🌐 نفق Cloudflare", b"adm:tunnel"),
            ],
            [
                Button.inline("👑 المشرفون", b"adm:admins"),
                Button.inline("🔄 تحديث", b"adm:menu"),
            ],
        ]
        return text, buttons

    async def on_admin_panel(self, event: events.NewMessage.Event) -> None:
        lang = await self.db.get_user_language(event.sender_id)
        if not await self._is_admin(event.sender_id):
            await event.reply(t(lang, "admin_only"), parse_mode="md")
            return
        text, buttons = await self._render_admin_home(self._is_owner(event.sender_id))
        await event.reply(text, buttons=buttons, parse_mode="md", link_preview=False)

    async def on_admin_callback(self, event: events.CallbackQuery.Event) -> None:
        uid = event.sender_id
        if not await self._is_admin(uid):
            await event.answer("⛔ للمشرفين فقط", alert=True)
            return

        action = event.pattern_match.group(1).decode("utf-8")
        is_owner = self._is_owner(uid)

        if action == "menu":
            text, buttons = await self._render_admin_home(is_owner)
            await event.answer()
            await event.edit(text, buttons=buttons, parse_mode="md", link_preview=False)
            return

        if action == "toggle_pause":
            rt = await self.db.get_runtime_settings()
            await self.db.update_runtime_settings({"bot_paused": not rt.bot_paused})
            text, buttons = await self._render_admin_home(is_owner)
            await event.answer("✅ تم التحديث")
            await event.edit(text, buttons=buttons, parse_mode="md", link_preview=False)
            return

        if action == "toggle_approval":
            rt = await self.db.get_runtime_settings()
            await self.db.update_runtime_settings(
                {"approval_required": not rt.approval_required}
            )
            text, buttons = await self._render_admin_home(is_owner)
            await event.answer("✅ تم التحديث")
            await event.edit(text, buttons=buttons, parse_mode="md", link_preview=False)
            return

        if action == "toggle_cache":
            rt = await self.db.get_runtime_settings()
            await self.db.update_runtime_settings({"cache_enabled": not rt.cache_enabled})
            text, buttons = await self._render_admin_home(is_owner)
            await event.answer("✅ تم التحديث")
            await event.edit(text, buttons=buttons, parse_mode="md", link_preview=False)
            return

        if action == "clear_cache":
            cleared = await self.db.clear_media_cache()
            text, buttons = await self._render_admin_home(is_owner)
            await event.answer(f"🧹 تم مسح {cleared} عنصر من الكاش", alert=True)
            await event.edit(text, buttons=buttons, parse_mode="md", link_preview=False)
            return

        if action == "plats" or action.startswith("plat:"):
            rt = await self.db.get_runtime_settings()
            if action.startswith("plat:"):
                pname = action.split(":", 1)[1]
                if pname in ALL_PLATFORMS:
                    cur_val = rt.enabled_platforms.get(pname, True)
                    rt = await self.db.update_runtime_settings(
                        {"enabled_platforms": {pname: not cur_val}}
                    )
            rows = []
            for p in ALL_PLATFORMS:
                on = rt.enabled_platforms.get(p, True)
                rows.append(
                    [
                        Button.inline(
                            f"{'🟢' if on else '🔴'} {p.capitalize()}",
                            f"adm:plat:{p}".encode(),
                        )
                    ]
                )
            rows.append([Button.inline("⬅️ رجوع", b"adm:menu")])
            await event.answer()
            await event.edit(
                "📡 **التحكم في المنصات**\nاضغط على أي منصة لتفعيلها أو تعطيلها فوراً:",
                buttons=rows,
                parse_mode="md",
            )
            return

        if action == "alerts" or action.startswith("alert:"):
            rt = await self.db.get_runtime_settings()
            if action == "alert:new":
                rt = await self.db.update_runtime_settings(
                    {"notify_new_user": not rt.notify_new_user}
                )
            elif action == "alert:appr":
                rt = await self.db.update_runtime_settings(
                    {"notify_approval_request": not rt.notify_approval_request}
                )
            rows = [
                [
                    Button.inline(
                        f"{'🟢' if rt.notify_new_user else '⚪'} تنبيه مستخدم جديد",
                        b"adm:alert:new",
                    )
                ],
                [
                    Button.inline(
                        f"{'🟢' if rt.notify_approval_request else '⚪'} تنبيه طلب موافقة",
                        b"adm:alert:appr",
                    )
                ],
                [Button.inline("⬅️ رجوع", b"adm:menu")],
            ]
            await event.answer()
            await event.edit(
                f"🔔 **تنبيهات الأدمن**\n• تنبيه الملفات الكبيرة: **{'معطّل' if rt.notify_large_file_mb == 0 else f'>= {rt.notify_large_file_mb} MB'}**",
                buttons=rows,
                parse_mode="md",
            )
            return

        if action == "tunnel" or action in ("tun:on", "tun:off"):
            if not self.tunnel:
                await event.answer("مدير النفق غير مفعّل", alert=True)
                return
            if action == "tun:on":
                await event.answer("⏳ جاري تشغيل نفق Cloudflare...")
                rt = await self.db.get_runtime_settings()
                st = await self.tunnel.start(token_override=rt.tunnel_token)
            elif action == "tun:off":
                await event.answer("جاري إيقاف النفق...")
                st = await self.tunnel.stop()
            else:
                await event.answer()
                st = self.tunnel.get_status()

            if st.running and st.url:
                msg_txt = (
                    "🌐 **نفق Cloudflare Tunnel (الوصول عن بُعد)**\n\n"
                    "• الحالة: **🟢 يعمل الآن**\n"
                    f"• رابط السيرفر للتطبيق:\n`{st.url}`\n"
                    f"• مفتاح الأمان: `{self.settings.admin_api_key}`\n\n"
                    "انسخ الرابط وضعه في تطبيق **Ali Tube Control** للاتصال من أي شبكة في العالم."
                )
                btns = [
                    [Button.inline("🛑 إيقاف النفق", b"adm:tun:off")],
                    [Button.inline("⬅️ رجوع", b"adm:menu")],
                ]
            else:
                err = f"\n⚠️ `{st.error}`" if st.error else ""
                msg_txt = (
                    "🌐 **نفق Cloudflare Tunnel (الوصول عن بُعد)**\n\n"
                    f"• الحالة: **⚪ متوقف**{err}\n"
                    "اضغط تشغيل لفتح رابط HTTPS آمن للاتصال من هاتفك خارج شبكة المنزل."
                )
                btns = [
                    [Button.inline("🚀 تشغيل النفق الآن", b"adm:tun:on")],
                    [Button.inline("⬅️ رجوع", b"adm:menu")],
                ]
            await event.edit(msg_txt, buttons=btns, parse_mode="md", link_preview=False)
            return

        if action == "pending":
            pending = await self.db.get_pending_users(limit=10)
            await event.answer()
            if not pending:
                await event.edit(
                    "⏳ **طلبات الموافقة المعلّقة**\n\nلا توجد طلبات معلّقة حالياً.",
                    buttons=[[Button.inline("⬅️ رجوع", b"adm:menu")]],
                    parse_mode="md",
                )
                return
            lines = []
            btns = []
            for u in pending:
                name = (u.first_name or "User").replace("*", "").replace("`", "'")
                uname = f" (@{u.username})" if u.username else ""
                lines.append(f"• **{name}**{uname} — `{u.user_id}`")
                btns.append(
                    [
                        Button.inline(f"✅ {name[:14]}", f"adm:appr:{u.user_id}".encode()),
                        Button.inline(f"❌ رفض", f"adm:rejt:{u.user_id}".encode()),
                    ]
                )
            btns.append([Button.inline("⬅️ رجوع", b"adm:menu")])
            await event.edit(
                "⏳ **طلبات الموافقة المعلّقة:**\n\n" + "\n".join(lines),
                buttons=btns,
                parse_mode="md",
            )
            return

        if action.startswith("appr:") or action.startswith("rejt:"):
            target_id = int(action.split(":", 1)[1])
            approved = action.startswith("appr:")
            await self.db.set_user_approval(
                target_id, "approved" if approved else "rejected"
            )
            await event.answer("✅ تمت الموافقة" if approved else "❌ تم الرفض")
            try:
                ulang = await self.db.get_user_language(target_id)
                key = "approval_granted_user" if approved else "approval_denied_user"
                await self.client.send_message(
                    target_id,
                    t(ulang, key, bot_name=self.settings.bot_name),
                    parse_mode="md",
                )
            except Exception:
                pass
            await event.edit(
                f"{'✅ تمت الموافقة على' if approved else '❌ تم رفض'} المستخدم `{target_id}`.",
                buttons=[[Button.inline("⬅️ لوحة التحكم", b"adm:menu")]],
                parse_mode="md",
            )
            return

        if action == "admins" or action.startswith("rmadm:"):
            if action.startswith("rmadm:"):
                if not is_owner:
                    await event.answer("⛔ للمالك الأساسي فقط", alert=True)
                    return
                rm_id = int(action.split(":", 1)[1])
                if rm_id not in self.settings.admin_ids:
                    await self.db.remove_admin(rm_id)
            extras = await self.db.list_extra_admins()
            await event.answer()
            owner_lines = "\n".join(f"• 👑 `{oid}` (المالك)" for oid in sorted(self.settings.admin_ids))
            extra_parts = []
            for a in extras:
                uname = f"(@{a['username']})" if a["username"] else ""
                extra_parts.append(f"• 🛡️ `{a['user_id']}` {a['first_name']} {uname}".strip())
            extra_lines = "\n".join(extra_parts) if extra_parts else "• لا يوجد مشرفون إضافيون."
            btns = []
            if is_owner:
                for a in extras:
                    btns.append(
                        [
                            Button.inline(
                                f"🗑️ إزالة المشرف {a['user_id']}",
                                f"adm:rmadm:{a['user_id']}".encode(),
                            )
                        ]
                    )
            btns.append([Button.inline("⬅️ رجوع", b"adm:menu")])
            await event.edit(
                f"👑 **المشرفون**\n\n**المالك:**\n{owner_lines}\n\n**المشرفون الإضافيون:**\n{extra_lines}\n\n"
                "لإضافة مشرف جديد (للمالك فقط): `/addadmin <User_ID>`",
                buttons=btns,
                parse_mode="md",
            )
            return

    # ------------------------------------------------------------------
    # Text Admin Commands
    # ------------------------------------------------------------------

    async def on_stats(self, event: events.NewMessage.Event) -> None:
        lang = await self.db.get_user_language(event.sender_id)
        if not await self._is_admin(event.sender_id):
            await event.reply(t(lang, "admin_only"), parse_mode="md")
            return

        snap = await self.db.get_stats()
        platform_lines = (
            "\n".join(
                f"• {name.capitalize()}: **{count}**"
                for name, count in snap.by_platform.items()
            )
            if snap.by_platform
            else "• —"
        )
        cache_line = (
            f"\n⚡ الكاش السريع: **{snap.cache_entries}** ملف | **{snap.cache_hits}** استخدام | توفير **{format_size(snap.cache_saved_bytes)}**"
        )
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
            )
            + cache_line,
            parse_mode="md",
        )

    async def on_users(self, event: events.NewMessage.Event) -> None:
        lang = await self.db.get_user_language(event.sender_id)
        if not await self._is_admin(event.sender_id):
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
            badge = " 🚫" if u.is_banned else (" ⏳" if u.approval_status == "pending" else "")
            lines.append(
                f"{idx}. {name} {uname} `{u.user_id}`{badge} — 📥 **{u.success_count}** (❌ {u.failed_count}) | 💾 {format_size(u.total_bytes)}"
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
        if not await self._is_admin(event.sender_id):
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
            for r in detail.recent_downloads[:5]:
                icon = "✅" if r["status"] == "success" else "❌"
                q_lbl = f" ({r['quality']})" if r.get("quality") else ""
                sz = f" — {format_size(int(r['file_size_bytes'] or 0))}" if r.get("file_size_bytes") else ""
                ch = f" • {r['channel']}" if r.get("channel") else ""
                title_part = f" | {str(r['title']).replace('*', '').replace('`', '')[:60]}" if r.get("title") else ""
                recent_lines.append(
                    f"{icon} {str(r['platform']).capitalize()}{q_lbl}{sz}{ch}{title_part}\n   {r['url']}"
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
        if not await self._is_admin(event.sender_id):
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
            icon = "⚡" if it.from_cache else ("✅" if it.status == "success" else "❌")
            ts = datetime.datetime.fromtimestamp(it.created_at).strftime("%Y-%m-%d %H:%M")
            q_lbl = f" ({it.quality})" if it.quality else ""
            sz = f" • {format_size(it.file_size_bytes)}" if it.file_size_bytes else ""
            ch = f" • 📺 {it.channel[:40]}" if it.channel else ""
            clean_title = it.title.replace("*", "").replace("`", "'")[:80]
            title_line = f"\n   🎬 {clean_title}" if clean_title else ""
            who = ""
            if target_uid is None:
                uname = f" @{it.username}" if it.username else ""
                who = f" | 👤 {(it.first_name or 'User').replace('*', '')}{uname} (`{it.user_id}`)"
            lines.append(
                f"{idx}. {icon} **{it.platform.capitalize()}**{q_lbl}{sz}{ch} • `{ts}`{who}{title_line}\n   🔗 {it.url}"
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
        if not await self._is_admin(event.sender_id):
            await event.reply(t(lang, "admin_only"), parse_mode="md")
            return

        raw = (event.pattern_match.group(1) or "").strip()
        args = raw.split()
        if len(args) == 2 and args[0].isdigit() and args[1].lower() == "reset":
            target_id = int(args[0])
            await self.db.set_user_quota(target_id, None, None, reset=True)
            await event.reply(t(lang, "setlimit_reset", user_id=target_id), parse_mode="md")
            return

        if len(args) < 3 or not all(a.isdigit() for a in args[:3]):
            await event.reply(t(lang, "setlimit_usage"), parse_mode="md")
            return

        target_id, vid_limit, mb_limit = int(args[0]), int(args[1]), int(args[2])
        max_file = int(args[3]) if len(args) >= 4 and args[3].isdigit() else None
        max_dur = int(args[4]) if len(args) >= 5 and args[4].isdigit() else None
        max_res = int(args[5]) if len(args) >= 6 and args[5].isdigit() else None

        await self.db.set_user_quota(
            target_id,
            vid_limit,
            mb_limit,
            max_file_mb=max_file,
            max_duration_min=max_dur,
            max_resolution=max_res,
        )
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
        if not await self._is_admin(event.sender_id):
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

    async def on_setmax(self, event: events.NewMessage.Event) -> None:
        lang = await self.db.get_user_language(event.sender_id)
        if not await self._is_admin(event.sender_id):
            await event.reply(t(lang, "admin_only"), parse_mode="md")
            return

        raw = (event.pattern_match.group(1) or "").strip()
        args = raw.split()
        if len(args) != 3 or not all(a.isdigit() for a in args):
            rt = await self.db.get_runtime_settings()
            await event.reply(
                "⚙️ **الحدود العامة للفيديو الواحد:**\n"
                "`/setmax <حجم_MB> <مدة_دقائق> <دقة>`\n"
                "مثال: `/setmax 300 60 1080` (ضع `0` لأي خانة مفتوحة)\n\n"
                f"📌 الحالي: حجم `{rt.default_max_file_mb}` MB • مدة `{rt.default_max_duration_min}` دقيقة • دقة `{rt.default_max_resolution}`p",
                parse_mode="md",
            )
            return

        fmb, dmin, res = int(args[0]), int(args[1]), int(args[2])
        await self.db.update_runtime_settings(
            {
                "default_max_file_mb": fmb,
                "default_max_duration_min": dmin,
                "default_max_resolution": res,
            }
        )
        await event.reply(
            f"✅ تم تحديث الحدود العامة:\n• أقصى حجم للملف: **{fmb or 'مفتوح'} MB**\n• أقصى مدة: **{dmin or 'مفتوح'} دقيقة**\n• أقصى دقة: **{res or 'مفتوح'}**",
            parse_mode="md",
        )

    async def on_ban(self, event: events.NewMessage.Event) -> None:
        lang = await self.db.get_user_language(event.sender_id)
        if not await self._is_admin(event.sender_id):
            await event.reply(t(lang, "admin_only"), parse_mode="md")
            return
        raw = (event.pattern_match.group(1) or "").strip()
        parts = raw.split(maxsplit=1)
        if not parts or not parts[0].isdigit():
            await event.reply("الاستخدام: `/ban <User_ID> [السبب]`", parse_mode="md")
            return
        target_id = int(parts[0])
        if target_id in self.settings.admin_ids:
            await event.reply("⛔ لا يمكن حظر المالك الأساسي.", parse_mode="md")
            return
        reason = parts[1] if len(parts) > 1 else ""
        await self.db.set_user_ban(target_id, True, reason)
        await event.reply(f"🚫 تم حظر المستخدم `{target_id}` بنجاح.", parse_mode="md")

    async def on_unban(self, event: events.NewMessage.Event) -> None:
        lang = await self.db.get_user_language(event.sender_id)
        if not await self._is_admin(event.sender_id):
            await event.reply(t(lang, "admin_only"), parse_mode="md")
            return
        uid_str = event.pattern_match.group(1)
        if not uid_str:
            await event.reply("الاستخدام: `/unban <User_ID>`", parse_mode="md")
            return
        target_id = int(uid_str)
        await self.db.set_user_ban(target_id, False, "")
        await event.reply(f"✅ تم فك حظر المستخدم `{target_id}`.", parse_mode="md")

    async def on_approve(self, event: events.NewMessage.Event) -> None:
        lang = await self.db.get_user_language(event.sender_id)
        if not await self._is_admin(event.sender_id):
            await event.reply(t(lang, "admin_only"), parse_mode="md")
            return
        uid_str = event.pattern_match.group(1)
        if not uid_str:
            await event.reply("الاستخدام: `/approve <User_ID>`", parse_mode="md")
            return
        target_id = int(uid_str)
        await self.db.set_user_approval(target_id, "approved")
        try:
            ulang = await self.db.get_user_language(target_id)
            await self.client.send_message(
                target_id,
                t(ulang, "approval_granted_user", bot_name=self.settings.bot_name),
                parse_mode="md",
            )
        except Exception:
            pass
        await event.reply(f"✅ تمت الموافقة على المستخدم `{target_id}`.", parse_mode="md")

    async def on_reject(self, event: events.NewMessage.Event) -> None:
        lang = await self.db.get_user_language(event.sender_id)
        if not await self._is_admin(event.sender_id):
            await event.reply(t(lang, "admin_only"), parse_mode="md")
            return
        uid_str = event.pattern_match.group(1)
        if not uid_str:
            await event.reply("الاستخدام: `/reject <User_ID>`", parse_mode="md")
            return
        target_id = int(uid_str)
        await self.db.set_user_approval(target_id, "rejected")
        try:
            ulang = await self.db.get_user_language(target_id)
            await self.client.send_message(
                target_id,
                t(ulang, "approval_denied_user", bot_name=self.settings.bot_name),
                parse_mode="md",
            )
        except Exception:
            pass
        await event.reply(f"❌ تم رفض المستخدم `{target_id}`.", parse_mode="md")

    async def on_addadmin(self, event: events.NewMessage.Event) -> None:
        lang = await self.db.get_user_language(event.sender_id)
        if not self._is_owner(event.sender_id):
            await event.reply(t(lang, "owner_only"), parse_mode="md")
            return
        raw = (event.pattern_match.group(1) or "").strip()
        parts = raw.split(maxsplit=1)
        if not parts or not parts[0].isdigit():
            await event.reply("الاستخدام: `/addadmin <User_ID> [ملاحظة]`", parse_mode="md")
            return
        target_id = int(parts[0])
        note = parts[1] if len(parts) > 1 else ""
        await self.db.add_admin(target_id, added_by=event.sender_id, note=note)
        await event.reply(f"👑 تم تعيين `{target_id}` كمشرف في البوت بنجاح.", parse_mode="md")

    async def on_deladmin(self, event: events.NewMessage.Event) -> None:
        lang = await self.db.get_user_language(event.sender_id)
        if not self._is_owner(event.sender_id):
            await event.reply(t(lang, "owner_only"), parse_mode="md")
            return
        uid_str = event.pattern_match.group(1)
        if not uid_str:
            await event.reply("الاستخدام: `/deladmin <User_ID>`", parse_mode="md")
            return
        target_id = int(uid_str)
        if target_id in self.settings.admin_ids:
            await event.reply("⛔ لا يمكن إزالة المالك الأساسي المعرّف في `.env`.", parse_mode="md")
            return
        removed = await self.db.remove_admin(target_id)
        if removed:
            await event.reply(f"✅ تمت إزالة المشرف `{target_id}`.", parse_mode="md")
        else:
            await event.reply(f"⚠️ الرقم `{target_id}` ليس في قائمة المشرفين الإضافيين.", parse_mode="md")

    async def on_admins(self, event: events.NewMessage.Event) -> None:
        lang = await self.db.get_user_language(event.sender_id)
        if not await self._is_admin(event.sender_id):
            await event.reply(t(lang, "admin_only"), parse_mode="md")
            return
        extras = await self.db.list_extra_admins()
        owners = "\n".join(f"• 👑 `{o}` (مالك)" for o in sorted(self.settings.admin_ids))
        ex = (
            "\n".join(f"• 🛡️ `{a['user_id']}` {a['first_name']}" for a in extras)
            if extras
            else "• لا يوجد."
        )
        await event.reply(
            f"👑 **المالك:**\n{owners}\n\n🛡️ **المشرفون الإضافيون:**\n{ex}",
            parse_mode="md",
        )

    async def on_blockword(self, event: events.NewMessage.Event) -> None:
        lang = await self.db.get_user_language(event.sender_id)
        if not await self._is_admin(event.sender_id):
            await event.reply(t(lang, "admin_only"), parse_mode="md")
            return
        word = (event.pattern_match.group(1) or "").strip().lower()
        if not word:
            await event.reply("الاستخدام: `/blockword <كلمة أو اسم قناة>`", parse_mode="md")
            return
        rt = await self.db.get_runtime_settings()
        kws = list(rt.blocked_keywords)
        if word not in kws:
            kws.append(word)
            await self.db.update_runtime_settings({"blocked_keywords": kws})
        await event.reply(f"🚫 تمت إضافة `{word}` إلى قائمة الكلمات المحظورة.", parse_mode="md")

    async def on_unblockword(self, event: events.NewMessage.Event) -> None:
        lang = await self.db.get_user_language(event.sender_id)
        if not await self._is_admin(event.sender_id):
            await event.reply(t(lang, "admin_only"), parse_mode="md")
            return
        word = (event.pattern_match.group(1) or "").strip().lower()
        if not word:
            await event.reply("الاستخدام: `/unblockword <كلمة>`", parse_mode="md")
            return
        rt = await self.db.get_runtime_settings()
        kws = [k for k in rt.blocked_keywords if k != word]
        await self.db.update_runtime_settings({"blocked_keywords": kws})
        await event.reply(f"✅ تمت إزالة `{word}` من قائمة الحظر.", parse_mode="md")

    async def on_blockwords(self, event: events.NewMessage.Event) -> None:
        lang = await self.db.get_user_language(event.sender_id)
        if not await self._is_admin(event.sender_id):
            await event.reply(t(lang, "admin_only"), parse_mode="md")
            return
        rt = await self.db.get_runtime_settings()
        if not rt.blocked_keywords:
            await event.reply("📋 قائمة الكلمات المحظورة فارغة.", parse_mode="md")
            return
        joined = "\n".join(f"• `{w}`" for w in rt.blocked_keywords)
        await event.reply(f"🚫 **الكلمات والقنوات المحظورة:**\n{joined}", parse_mode="md")

    async def on_tunnel(self, event: events.NewMessage.Event) -> None:
        lang = await self.db.get_user_language(event.sender_id)
        if not await self._is_admin(event.sender_id):
            await event.reply(t(lang, "admin_only"), parse_mode="md")
            return
        if not self.tunnel:
            await event.reply("⚠️ مدير النفق غير متوفر.", parse_mode="md")
            return

        arg = (event.pattern_match.group(1) or "").strip().lower()
        if arg == "off":
            await self.tunnel.stop()
            await event.reply("🛑 تم إيقاف نفق Cloudflare.", parse_mode="md")
            return

        if arg == "on" or not self.tunnel.get_status().running:
            msg = await event.reply("⏳ جاري تشغيل نفق Cloudflare للوصول عن بُعد...", parse_mode="md")
            rt = await self.db.get_runtime_settings()
            st = await self.tunnel.start(token_override=rt.tunnel_token)
            if st.running and st.url:
                await msg.edit(
                    f"🌐 **نفق Cloudflare يعمل الآن!**\n\n"
                    f"• رابط التطبيق (يعمل من أي شبكة 4G/5G):\n`{st.url}`\n"
                    f"• مفتاح الأمان:\n`{self.settings.admin_api_key}`\n\n"
                    "لإيقافه أرسل `/tunnel off`",
                    parse_mode="md",
                    link_preview=False,
                )
            else:
                await msg.edit(f"❌ تعذّر تشغيل النفق: `{st.error}`", parse_mode="md")
        else:
            st = self.tunnel.get_status()
            await event.reply(
                f"🌐 **النفق يعمل بالفعل:**\n`{st.url}`\nلإيقافه أرسل `/tunnel off`",
                parse_mode="md",
                link_preview=False,
            )

    async def on_direct_msg(self, event: events.NewMessage.Event) -> None:
        lang = await self.db.get_user_language(event.sender_id)
        if not await self._is_admin(event.sender_id):
            await event.reply(t(lang, "admin_only"), parse_mode="md")
            return
        raw = (event.pattern_match.group(1) or "").strip()
        parts = raw.split(maxsplit=1)
        if len(parts) < 2 or not parts[0].isdigit():
            await event.reply("الاستخدام: `/msg <User_ID> نص الرسالة`", parse_mode="md")
            return
        target_id = int(parts[0])
        try:
            await self.client.send_message(target_id, parts[1])
            await event.reply(f"✅ تم إرسال الرسالة إلى `{target_id}`.", parse_mode="md")
        except Exception as exc:
            await event.reply(f"❌ تعذّر الإرسال: `{exc}`", parse_mode="md")

    async def on_broadcast(self, event: events.NewMessage.Event) -> None:
        lang = await self.db.get_user_language(event.sender_id)
        if not await self._is_admin(event.sender_id):
            await event.reply(t(lang, "admin_only"), parse_mode="md")
            return

        broadcast_text = (event.pattern_match.group(1) or "").strip()
        reply_msg = await event.get_reply_message() if event.is_reply else None

        if not broadcast_text and not reply_msg:
            await event.reply(t(lang, "broadcast_usage"), parse_mode="md")
            return

        user_ids = await self.db.get_all_user_ids(only_active=True)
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
