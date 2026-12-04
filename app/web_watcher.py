"""پایش خبرگزاری‌ها از طریق RSS (هر WEB_POLL_INTERVAL ثانیه)."""
from __future__ import annotations

import asyncio
import html
import logging
import re

import aiohttp
import feedparser

from .config import Config, load_feeds
from .pipeline import NewsPipeline

log = logging.getLogger(__name__)

_UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
_TAG = re.compile(r"<[^>]+>")


def _strip_html(text: str) -> str:
    return html.unescape(_TAG.sub(" ", text or "")).strip()


async def _check_feed(session: aiohttp.ClientSession, pipeline: NewsPipeline,
                      feed: dict, broadcast: bool) -> None:
    url = feed["url"]
    async with session.get(url, headers={"User-Agent": _UA}) as resp:
        if resp.status != 200:
            raise RuntimeError(f"HTTP {resp.status}")
        content = await resp.read()

    parsed = feedparser.parse(content)
    entries = list(parsed.entries)[:25]
    for entry in entries:
        title = _strip_html(entry.get("title", ""))
        summary = _strip_html(entry.get("summary", entry.get("description", "")))
        link = entry.get("link", "")
        text = f"{title}\n\n{summary}" if summary else title
        if not text:
            continue
        item = await pipeline.handle(
            text, source=feed.get("name", "وب"), url=link,
            title=title, broadcast=broadcast)
        if item is not None:
            log.info("web news captured [%s]: %s", feed.get("name"), title[:70])


async def run(pipeline: NewsPipeline, cfg: Config) -> None:
    feeds = load_feeds()
    if not feeds:
        log.warning("config/feeds.json خالی است؛ پایش وب غیرفعال می‌ماند")
        return

    # در اولین اجرا فقط فیدها را «ثبت» می‌کنیم تا تاریخچهٔ قدیمی ارسال نشود.
    # اگر دیتابیس قبلاً خبری داشته باشد (اجرای دوره‌ای مثل GitHub Actions)، از همان ابتدا ارسال کن.
    has_history = bool(await pipeline.db.recent_news(1))
    broadcast = cfg.broadcast_on_first_run or has_history
    log.info("web watcher started: %d feeds, every %ds",
             len(feeds), cfg.web_poll_interval)

    async with aiohttp.ClientSession(
        timeout=aiohttp.ClientTimeout(total=30),
        headers={"User-Agent": _UA},
    ) as session:
        while True:
            for feed in feeds:
                try:
                    await _check_feed(session, pipeline, feed, broadcast)
                except Exception as e:  # noqa: BLE001
                    log.warning("feed failed [%s]: %s", feed.get("url"), e)
                await asyncio.sleep(1)  # مهربان با سرورها
            broadcast = True
            await asyncio.sleep(cfg.web_poll_interval)
