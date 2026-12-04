"""مانیتور لحظه‌ای کانال‌های تلگرامی با Telethon (یوزربات)."""
from __future__ import annotations

import logging

from .config import Config, load_channels
from .pipeline import NewsPipeline

log = logging.getLogger(__name__)


async def run(pipeline: NewsPipeline, cfg: Config, extra_channels: list[str] | None = None) -> None:
    """تا وقتی قطع نشود، پیام‌های جدید کانال‌ها را به خط لوله می‌سپارد.

    نیاز به API_ID / API_HASH (my.telegram.org) و فایل سشن ساخته‌شده با
    scripts/tg_login.py دارد.
    """
    try:
        from telethon import TelegramClient, events
    except ImportError:
        log.error("telethon نصب نشده؛ مانیتور کانال‌ها غیرفعال است (pip install telethon)")
        return

    channels = list(dict.fromkeys(load_channels() + (extra_channels or [])))
    if not channels:
        log.warning("کانالی برای مانیتور تعریف نشده (config/channels.json)")
        return

    client = TelegramClient(cfg.tg_session, cfg.api_id, cfg.api_hash)
    await client.start()
    log.info("telegram watcher started: %d channels -> %s", len(channels), channels)

    @client.on(events.NewMessage(chats=channels))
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
