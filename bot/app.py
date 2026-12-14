from __future__ import annotations

import asyncio
import logging
from typing import Optional

import uvicorn
from telethon import TelegramClient
from telethon.errors import FloodWaitError
from telethon.tl.functions.bots import SetBotCommandsRequest
from telethon.tl.types import BotCommand, BotCommandScopeDefault

from bot.admin_api import BotRuntimeBridge, create_admin_app
from bot.config import Settings, load_settings
from bot.database import Database
from bot.handlers.admin import AdminHandlers
from bot.handlers.user import UserHandlers
from bot.ptb_app import run_bot_api
from bot.rate_limiter import RateLimiter
from bot.services.downloader import MediaDownloader
from bot.services.tunnel import CloudflareTunnelManager

logger = logging.getLogger(__name__)


def configure_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level, logging.INFO),
        format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    )
    logging.getLogger("telethon").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("telegram").setLevel(logging.WARNING)
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)


async def _run_mtproto(
    settings: Settings,
    db: Database,
    rate_limiter: RateLimiter,
    downloader: MediaDownloader,
    bridge: Optional[BotRuntimeBridge] = None,
    tunnel: Optional[CloudflareTunnelManager] = None,
) -> None:
    assert settings.api_id is not None and settings.api_hash is not None
    client = TelegramClient(
        str(settings.session_path),
        settings.api_id,
        settings.api_hash,
        connection_retries=None,
        retry_delay=5,
        auto_reconnect=True,
    )

    UserHandlers(client, settings, db, rate_limiter, downloader).register()
    AdminHandlers(client, settings, db, rate_limiter, tunnel=tunnel).register()

    while True:
        try:
            await client.start(bot_token=settings.bot_token)
            break
        except (ConnectionError, OSError, asyncio.TimeoutError) as exc:
            logger.warning("Waiting for network to reach Telegram (%s); retrying in 10s...", exc)
            await asyncio.sleep(10)

    try:
        await client(
            SetBotCommandsRequest(
                scope=BotCommandScopeDefault(),
                lang_code="",
                commands=[
                    BotCommand("start", "بدء استخدام البوت / Start bot"),
                    BotCommand("help", "طريقة الاستخدام / Help"),
                    BotCommand("lang", "تغيير اللغة / Switch language"),
                    BotCommand("quota", "حصتك اليومية / Daily quota"),
                    BotCommand("myid", "رقم حسابك / Your User ID"),
                ],
            )
        )
    except Exception as exc:
        logger.warning("Could not register bot commands menu: %s", exc)

    me = await client.get_me()
    if bridge is not None:
        bridge.bot_username = me.username or ""

        async def _api_broadcast(text: str) -> tuple[int, int]:
            user_ids = await db.get_all_user_ids(only_active=True)
            sent = 0
            failed = 0
            for uid in user_ids:
                try:
                    await client.send_message(uid, text)
                    sent += 1
                except FloodWaitError as fw:
                    await asyncio.sleep(fw.seconds + 1)
                    try:
                        await client.send_message(uid, text)
                        sent += 1
                    except Exception:
                        failed += 1
                except Exception:
                    failed += 1
                await asyncio.sleep(0.05)
            return sent, failed

        async def _api_send_user_msg(user_id: int, text: str) -> bool:
            try:
                await client.send_message(user_id, text)
                return True
            except Exception as exc:
                logger.warning("Failed sending direct message to %s: %s", user_id, exc)
                return False

        bridge.broadcast_fn = _api_broadcast
        bridge.send_user_msg_fn = _api_send_user_msg

    logger.info(
        "%s is running in MTProto mode (max %s) as @%s (id=%s)",
        settings.bot_name,
        settings.max_limit_label,
        me.username,
        me.id,
    )

    # Auto-start Cloudflare Tunnel if enabled in settings
    if tunnel is not None:
        rt = await db.get_runtime_settings()
        if rt.tunnel_auto_start:
            st = await tunnel.start(token_override=rt.tunnel_token)
            if st.running and st.url:
                for oid in settings.admin_ids:
                    try:
                        await client.send_message(
                            oid,
                            f"🌐 **تم تشغيل نفق Cloudflare تلقائياً:**\n`{st.url}`",
                            parse_mode="md",
                            link_preview=False,
                        )
                    except Exception:
                        pass

    try:
        while True:
            try:
                await client.run_until_disconnected()
                break
            except (ConnectionError, OSError, asyncio.TimeoutError) as exc:
                logger.warning(
                    "Telegram connection lost (%s); reconnecting automatically in 10s...",
                    exc,
                )
                await asyncio.sleep(10)
                if not client.is_connected():
                    try:
                        await client.connect()
                    except Exception:
                        pass
    finally:
        logger.info("Shutting down %s...", settings.bot_name)
        await client.disconnect()


async def run_bot(settings: Settings) -> None:
    configure_logging(settings.log_level)
    logger.info("Starting %s v2.0...", settings.bot_name)

    db = Database(
        settings.db_path,
        default_daily_video_limit=settings.default_daily_video_limit,
        default_daily_mb_limit=settings.default_daily_mb_limit,
        default_max_concurrent=settings.max_concurrent_downloads,
        default_rate_limit_count=settings.user_rate_limit_count,
        default_rate_limit_window=settings.user_rate_limit_window_seconds,
        default_tunnel_token=settings.cloudflare_tunnel_token,
    )
    await db.init()

    rt = await db.get_runtime_settings()
    rate_limiter = RateLimiter(
        max_concurrent=rt.max_concurrent_downloads,
        max_requests=rt.rate_limit_count,
        window_seconds=rt.rate_limit_window_seconds,
    )
    downloader = MediaDownloader(settings)
    tunnel = CloudflareTunnelManager(
        local_port=settings.admin_api_port,
        tunnel_token=rt.tunnel_token or settings.cloudflare_tunnel_token,
    )
    bridge = BotRuntimeBridge(
        settings=settings,
        db=db,
        rate_limiter=rate_limiter,
        tunnel=tunnel,
    )

    api_server: Optional[uvicorn.Server] = None
    api_task: Optional[asyncio.Task] = None

    if settings.admin_api_enabled:
        fastapi_app = create_admin_app(bridge)
        uv_config = uvicorn.Config(
            fastapi_app,
            host=settings.admin_api_host,
            port=settings.admin_api_port,
            log_level="warning",
            access_log=False,
        )
        api_server = uvicorn.Server(uv_config)
        api_task = asyncio.create_task(api_server.serve())
        logger.info(
            "Admin Control API listening on http://%s:%s",
            settings.admin_api_host,
            settings.admin_api_port,
        )

    try:
        if settings.use_mtproto:
            await _run_mtproto(
                settings, db, rate_limiter, downloader, bridge=bridge, tunnel=tunnel
            )
        else:
            await run_bot_api(settings, db, rate_limiter, downloader, bridge=bridge)
    finally:
        await tunnel.stop()
        if api_server is not None:
            api_server.should_exit = True
        if api_task is not None:
            try:
                await asyncio.wait_for(api_task, timeout=5.0)
            except Exception:
                api_task.cancel()
        await db.close()


def main() -> None:
    settings = load_settings()
    try:
        asyncio.run(run_bot(settings))
    except KeyboardInterrupt:
        pass
