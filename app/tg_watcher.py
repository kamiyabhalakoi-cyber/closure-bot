"""مانیتور لحظه‌ای کانال‌های تلگرامی با Telethon."""
from __future__ import annotations

import asyncio
import logging
from pathlib import Path

from .config import Config, load_channels
from .pipeline import NewsPipeline

log = logging.getLogger(__name__)


async def run(pipeline: NewsPipeline, cfg: Config, extra_channels: list[str] | None = None) -> None:
    """تا وقتی قطع نشود، پیام‌های جدید کانال‌ها را به خط لوله می‌سپارد.

    احراز هویت: اگر فایل سشن کاربری موجود باشد از آن استفاده می‌شود؛
    در غیر این صورت ورود با توکن ربات (بدون نیاز به کد تأیید — مناسب
    GitHub Actions). در حالت توکن ربات باید ربات در کانال‌ها ادمین باشد.
    """
    try:
        from telethon import TelegramClient, events
        from telethon.errors import FloodWaitError
        from telethon.sessions import StringSession
    except ImportError:
        log.error("telethon نصب نشده؛ مانیتور کانال‌ها غیرفعال است (pip install telethon)")
        return

    channels = list(dict.fromkeys(load_channels() + (extra_channels or [])))
    if not channels:
        log.warning("کانالی برای مانیتور تعریف نشده (config/channels.json)")
        return

    session_file = Path(cfg.tg_session + ".session")
    string_file = Path(str(cfg.tg_session) + "_mtproto.txt")
    if cfg.tg_user_session:
        # اولویت با سشن کاربری (اکانت دوم) — خواندن کانال‌ها بدون نیاز به ادمین
        client = TelegramClient(StringSession(cfg.tg_user_session), cfg.api_id, cfg.api_hash)
        await client.connect()
        if await client.is_user_authorized():
            log.info("telegram watcher: USER session (account #2) loaded")
        else:
            log.error("telegram watcher: user session نامعتبر است — برگشت به توکن ربات")
            await client.disconnect()
            client = None
    else:
        client = None
    if client is None and session_file.exists():
        client = TelegramClient(cfg.tg_session, cfg.api_id, cfg.api_hash)
        await client.start()
        log.info("telegram watcher: user session loaded (%s)", session_file.name)
    elif client is None:
        # سشن MTProto ذخیره می‌شود تا ورود فقط یک بار انجام شود (FloodWait نگیریم)
        saved = string_file.read_text().strip() if string_file.exists() else ""
        client = TelegramClient(StringSession(saved or ""), cfg.api_id, cfg.api_hash)
        try:
            await client.start(bot_token=cfg.bot_token)
        except FloodWaitError as e:
            log.warning("FloodWait: %s ثانیه تا ورود بعدی مانیتور کانال — در نشست‌های بعدی خودکار درست می‌شود",
                        e.seconds)
            await asyncio.sleep(min(int(e.seconds) + 2, 225))
            return
        string_file.write_text(client.session.save())
        log.info("telegram watcher: bot session via bot_token%s",
                 " (session cached)" if saved else " (first login — session cached)")

    # فقط کانال‌هایی که عضوشان هستیم رویداد می‌دهند
    async def probe() -> tuple[list[str], list[str]]:
        ok: list[str] = []
        no: list[str] = []
        for ch in channels:
            try:
                entity = await client.get_entity(ch)
                (no if getattr(entity, "left", False) else ok).append(ch)
            except Exception:
                no.append(ch)
        return ok, no

    available, missing = await probe()
    while not available:
        log.warning(
            "هیچ کانالی در دسترس نیست — ربات را ادمین کنید (%s)؛ ۶۰ ثانیه دیگر دوباره بررسی می‌شود",
            ", ".join(missing) or "?")
        await asyncio.sleep(60)
        available, missing = await probe()
    if missing:
        log.warning("کانال‌های در دسترس نیستند — ربات را ادمین کنید: %s",
                    ", ".join(missing))

    log.info("telegram watcher started: %d channels -> %s", len(available), available)

    # پر کردن شکاف بین نشست‌ها: آخرین پیام‌های هر کانال (ضدتکرار مانع ارسال تکراری است)
    has_history = bool(await pipeline.db.recent_news(1))
    backlog_broadcast = cfg.broadcast_on_first_run or has_history
    for ch in available:
        try:
            for msg in await client.get_messages(ch, limit=10):
                text = msg.raw_text or ""
                if not text:
                    continue
                item = await pipeline.handle(text, source=f"کانال {ch}",
                                             broadcast=backlog_broadcast)
                if item is not None:
                    log.info("tg backlog captured [@%s]: %s", ch,
                             item.text[:70].replace("\n", " "))
        except Exception:
            log.warning("backlog fetch failed for %s", ch)

    @client.on(events.NewMessage(chats=available))
    async def handler(event):  # noqa: ANN001, ANN202
        text = event.raw_text or ""
        if not text:
            return
        chat = await event.get_chat()
        title = getattr(chat, "title", None) or getattr(chat, "username", None) or str(event.chat_id)
        item = await pipeline.handle(text, source=f"کانال {title}")
        if item is not None:
            log.info("tg news captured [@%s]: %s", title, item.text[:70].replace("\n", " "))

    await client.run_until_disconnected()
