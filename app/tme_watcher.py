"""پایش کانال‌های تلگرامی از پیش‌نمایش عمومی t.me/s — بدون نیاز به ادمین/API."""
from __future__ import annotations

import asyncio
import html
import logging
import re

import aiohttp

from .config import Config, load_channels
from .pipeline import NewsPipeline

log = logging.getLogger(__name__)

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")

TEXT_RE = re.compile(r'<div class="tgme_widget_message_text[^"]*"[^>]*>([\s\S]*?)</div>')
LINK_RE = re.compile(r'href="(https://t\.me/[^"]+/\d+)"')


def strip_tags(fragment: str) -> str:
    s = re.sub(r"<br\s*/?>", "\n", fragment, flags=re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def parse_tme_preview(page: str, limit: int = 20) -> list[dict]:
    """پیام‌های اخیر از HTML صفحهٔ t.me/s/<username> → [{text, url}]."""
    posts: list[dict] = []
    for wrap in page.split("tgme_widget_message_wrap")[1 : limit + 1]:
        tm = TEXT_RE.search(wrap)
        if not tm:
            continue
        text = strip_tags(tm.group(1))
        if not text:
            continue
        lm = LINK_RE.search(wrap)
        posts.append({"text": text, "url": lm.group(1) if lm else ""})
    return posts


async def run(pipeline: NewsPipeline, cfg: Config,
              extra_channels: list[str] | None = None) -> None:
    """تا وقتی قطع نشود، پیام‌های جدید کانال‌ها را از t.me/s می‌خواند."""
    channels = list(dict.fromkeys(load_channels() + (extra_channels or [])))
    if not channels:
        log.warning("کانالی برای مانیتور تعریف نشده (config/channels.json)")
        return

    log.info("tme watcher started: %d channels via t.me/s -> %s", len(channels), channels)
    # در اولین اجرای عمر ربات، تاریخچه فقط «ثبت» می‌شود تا ارسال تکراری نشود
    has_history = bool(await pipeline.db.recent_news(1))
    broadcast = cfg.broadcast_on_first_run or has_history

    timeout = aiohttp.ClientTimeout(total=25)
    async with aiohttp.ClientSession(headers={"User-Agent": UA}) as session:
        while True:
            for ch in channels:
                try:
                    async with session.get(f"https://t.me/s/{ch}",
                                           timeout=timeout) as resp:
                        if resp.status != 200:
                            log.warning("t.me/s %s -> HTTP %s", ch, resp.status)
                            continue
                        page = await resp.text()
                except Exception as exc:  # noqa: BLE001
                    log.warning("t.me/s fetch failed [%s]: %s", ch, exc)
                    continue
                for post in parse_tme_preview(page):
                    item = await pipeline.handle(
                        post["text"], source=f"کانال {ch}",
                        url=post["url"], broadcast=broadcast)
                    if item is not None:
                        log.info("tme news captured [@%s]: %s", ch,
                                 item.text[:70].replace("\n", " "))
            await asyncio.sleep(max(60, cfg.web_poll_interval // 2))
