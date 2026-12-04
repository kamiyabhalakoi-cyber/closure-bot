"""خط لولهٔ مشترک دریافت خبر: استخراج → تشخیص تکرار → ذخیره → ارسال."""
from __future__ import annotations

import logging

from aiogram import Bot

from .broadcaster import deliver
from .db import Database
from .extractor import Deduper, NewsItem, extract

log = logging.getLogger(__name__)


class NewsPipeline:
    def __init__(self, bot: Bot, db: Database, broadcast_on_first: bool = False,
                 channel: str = ""):
        self.bot = bot
        self.db = db
        self.deduper = Deduper()
        self.broadcast_on_first = broadcast_on_first
        self.channel = channel

    async def handle(self, text: str, source: str = "", url: str = "",
                     title: str = "", force: bool = False,
                     broadcast: bool = True) -> NewsItem | None:
        """متن ورودی را بررسی و در صورت خبر بودن، ارسال می‌کند.

        force=True (ورودی ادمین) حتی اگر قبلاً ارسال شده باشد، دوباره می‌فرستد.
        broadcast=False فقط ثبت می‌کند (برای اولین اجرای پایش وب).
        """
        item = extract(text, source=source, url=url, title=title)
        if item is None:
            return None
        if not force and self.deduper.is_duplicate(item):
            # ادغام منبع + ارتقای اعتبار (شایعه → تأیید رسمی)
            import difflib

            from .extractor import classify_reliability

            recent = await self.db.recent_news(40)
            target = None
            for r in recent:
                if r["hash"] == item.hash:
                    target = r
                    break
            if target is None:
                for r in recent:
                    ratio = difflib.SequenceMatcher(
                        None, (r["text"] or "")[:200], item.text[:200]).ratio()
                    if ratio >= 0.55:
                        target = r
                        break
            if target is not None:
                await self.db.merge_source(target["id"], item.source)
                old_rel = classify_reliability(target["text"] or "")
                if old_rel in ("unverified", "rumor") and item.reliability == "confirmed":
                    merged = " · ".join(p for p in (target["source"], item.source) if p)
                    item.source = merged
                    log.info("reliability upgrade -> redeliver: %s", item.text[:60])
                    await deliver(self.bot, self.db, item, target["id"],
                                  channel=self.channel or None)
            log.debug("duplicate skipped: %s", item.text[:60])
            return None
        news_id = await self.db.save_news(item)
        if news_id is None:
            if not force:
                return None
            # برای ارسال اجباری، آیدی خبر قبلی را پیدا کن
            cur = await self.db.db.execute(
                "SELECT id FROM news WHERE hash=?", (item.hash,)
            )
            row = await cur.fetchone()
            news_id = row["id"] if row else 0
        self.deduper.remember(item)
        if broadcast or force:
            await deliver(self.bot, self.db, item, news_id,
                          channel=self.channel or None)
        return item
