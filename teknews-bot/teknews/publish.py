# -*- coding: utf-8 -*-
"""⑦/۶ موتور انتشار تلگرام — فقط Bot API رسمی (aiogram 3)، نه userbot.

پست عمومی: تیتر/متن/هشتگ/امضا — بدون «منبع»، بدون لینک، بدون دکمه.
منبع فقط در دیتابیس و در پیش‌نمایش خصوصی ادمین (حالت REVIEW).
rate limit + مدیریت 429 (retry_after) + HTML + تصویر + پین خبر فوری.
ورودی q:localized → تلگرام
"""
from __future__ import annotations

import asyncio
import html
import json
from pathlib import Path

from .writer import SIGNATURE, hashtags_for, strip_html, strip_urls

PENDING_PATH = Path("data/review_pending.json")


def build_caption(job: dict) -> str:
    """قالب HTML پست عمومی — هیچ URL یا نام منبعی در آن نیست."""
    title = html.escape(strip_html(job.get("post_title") or job["lead"]["title"]))
    # Defense in depth: legacy queue items must not render feed HTML literally in Telegram.
    body = html.escape(strip_urls(strip_html(job.get("summary") or "")))
    tags = html.escape(" ".join(job.get("hashtags") or
                                hashtags_for(job.get("post_title", ""))))
    return f"<b>{title}</b>\n\n{body}\n\n{tags}\n{SIGNATURE}"


def build_preview(job: dict) -> str:
    """پیش‌نمایش خصوصی ادمین (REVIEW) — تنها جایی که منبع دیده می‌شود."""
    lead = job["lead"]
    src = html.escape(job.get("source_name") or lead.get("source_name", "—"))
    url = html.escape(lead.get("url", ""))
    klass = job.get("content_class", "news")
    return (build_caption(job) +
            f"\n\n———\n📰 منبع: <b>{src}</b> — {url}\n"
            f"امتیاز: {job.get('score', '?')} | دسته: {klass}")


def save_pending(job: dict):
    PENDING_PATH.parent.mkdir(parents=True, exist_ok=True)
    data = {}
    if PENDING_PATH.exists():
        try:
            data = json.loads(PENDING_PATH.read_text(encoding="utf-8"))
        except Exception:
            data = {}
    data[str(job["cluster_id"])] = {
        "post_title": job.get("post_title"), "summary": job.get("summary"),
        "hashtags": job.get("hashtags"), "lead": job.get("lead")}
    PENDING_PATH.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def pop_pending(cluster_id: str) -> dict | None:
    if not PENDING_PATH.exists():
        return None
    try:
        data = json.loads(PENDING_PATH.read_text(encoding="utf-8"))
    except Exception:
        return None
    job = data.pop(str(cluster_id), None)
    PENDING_PATH.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return job


async def find_news_image(query: str, article_url: str = "") -> str:
    """تصویر واقعی خبر با Serper (Google Images) — فقط fallback وقتی خبر بی‌تصویر است.

    محافظ: اول تصویرِ همان دامنهٔ خبر، سپس رسانه‌های شناخته‌شده؛ در غیر این صورت «بدون تصویر»
    (هرگز تصویر غلط/تصادفی فرستاده نشود).
    """
    import os
    import re
    import httpx
    from .budget import spend
    key = os.environ.get("SERPER_API_KEY", "").strip()
    if not key or not query:
        return ""
    if not spend("serper", 100, "day"):   # سقف ۱۰۰ جست‌وجو/روز (زیر ۵۰هزار اعتبار)
        return ""
    known = ("theverge.com", "techcrunch.com", "wired.com", "arstechnica.com",
             "engadget.com", "gsmarena.com", "reuters.com", "apnews.com", "bbc.",
             "cnet.com", "tomsguide.com", "9to5mac.com", "9to5google.com",
             "androidauthority.com", "techradar.com", "digitaltrends.com",
             "notebookcheck.net", "polygon.com", "kotaku.com", "gamesradar.com",
             "theguardian.com", "nytimes.com", "bloomberg.com", "zoomit.ir",
             "digiato.com", "theverge.com", "arabnews.com", "aljazeera.com")
    try:
        async with httpx.AsyncClient(timeout=15) as c:
            r = await c.post(
                "https://google.serper.dev/images",
                headers={"X-API-KEY": key, "Content-Type": "application/json"},
                json={"q": query[:110], "num": 10})
            r.raise_for_status()
            items = r.json().get("images", []) or []
    except Exception:
        return ""
    m = re.search(r"https?://(?:www\.)?([^/]+)", article_url or "")
    src_dom = (m.group(1) if m else "").lower()

    def _dom(it):
        return (it.get("domain") or "").lower()

    for it in items:                      # ۱) تصویر از خودِ دامنهٔ خبر
        u = it.get("imageUrl") or ""
        d = _dom(it)
        if u and src_dom and d and (src_dom in d or d in src_dom):
            return u
    for it in items:                      # ۲) رسانهٔ شناخته‌شده
        u = it.get("imageUrl") or ""
        d = _dom(it)
        if u and any(k in d for k in known):
            return u
    # ۳) قاعدهٔ واژگان: تصویر باید ≥۲ واژهٔ کلیدیِ تیتر خبر را داشته باشد (نه تصویر تصادفی)
    def _toks(s):
        return {w for w in re.findall(r"[a-z0-9\u0600-\u06FF]{3,}", (s or "").lower())}
    qtoks = _toks(query)
    best, best_n = "", 2
    for it in items:
        u = it.get("imageUrl") or ""
        if not u:
            continue
        n = len(qtoks & _toks(it.get("title") or ""))
        if n >= best_n:
            best, best_n = u, n
    return best


async def find_stock_image(query: str) -> str:
    """تصویر تمایی Unsplash — فقط برای محتوای نرم (guide/opinion)؛ هرگز برای news.

    قانون «عکس واقعی خود خبر» برای خبرهای سخت پابرجاست؛ این فقط پوشش بصری تمایی است.
    """
    import os
    import httpx
    key = os.environ.get("UNSPLASH_ACCESS_KEY", "").strip()
    if not key or not query:
        return ""
    try:
        async with httpx.AsyncClient(timeout=15) as c:
            r = await c.get(
                "https://api.unsplash.com/photos/random",
                params={"query": query[:100], "orientation": "landscape",
                        "utm_source": "teknews_farsi"},
                headers={"Authorization": f"Client-ID {key}"})
            r.raise_for_status()
            return (r.json().get("urls") or {}).get("regular") or ""
    except Exception:
        return ""


class Publisher:
    def __init__(self, bot, target_chat: str, admin_ids: list,
                 mode: str = "AUTO", pin_breaking: bool = True):
        self.bot = bot
        self.target = target_chat
        self.admin_ids = admin_ids
        self.mode = mode
        self.pin_breaking = pin_breaking

    async def _send(self, job: dict):
        from aiogram.exceptions import TelegramRetryAfter
        cap = build_caption(job)                    # بدون دکمه و بدون لینک
        img = job.get("image_url") or job["lead"].get("image_url")
        if not img:                                 # fallback: تصویر واقعی از Google Images
            img = await find_news_image(job["lead"].get("title", ""),
                                        job["lead"].get("url", ""))
        if not img and job.get("content_class", "news") != "news":
            # فقط guide/opinion: پوشش تمایی Unsplash — برای news هرگز (عکس واقعی خود خبر)
            img = await find_stock_image(job.get("post_title") or
                                         job["lead"].get("title", ""))
        for attempt in range(4):
            try:
                if img:
                    msg = await self.bot.send_photo(
                        self.target, photo=img, caption=cap, parse_mode="HTML")
                else:
                    msg = await self.bot.send_message(
                        self.target, cap, parse_mode="HTML",
                        disable_web_page_preview=True)
                if job.get("breaking") and self.pin_breaking:
                    await self.bot.pin_chat_message(self.target, msg.message_id)
                return msg
            except TelegramRetryAfter as e:            # 429 — رعایت retry_after
                await asyncio.sleep(e.retry_after + 1)
            except Exception:
                await asyncio.sleep(3 * (attempt + 1))
        return None

    async def _review(self, job: dict):
        """حالت REVIEW: پیش‌نمایشِ دارای منبع، فقط برای ادمین."""
        from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
        from aiogram.utils.keyboard import InlineKeyboardBuilder
        save_pending(job)
        cap = "🔎 <b>خبر برای تأیید</b>\n\n" + build_preview(job)
        kb = InlineKeyboardBuilder()
        kb.button(text="✅ تأیید", callback_data=f"review:ok:{job['cluster_id']}")
        kb.button(text="❌ رد", callback_data=f"review:no:{job['cluster_id']}")
        for admin in self.admin_ids:
            await self.bot.send_message(admin, cap, parse_mode="HTML",
                                        reply_markup=kb.as_markup())

    async def handle(self, job: dict):
        if self.mode == "REVIEW":
            return await self._review(job)
        return await self._send(job)

    async def run(self, queue_in, gap_fn=None):
        """حلقهٔ انتشار با ریتم انسانی (gap_fn → ثانیهٔ انتظار)."""
        from .infra import log
        while True:
            msg = await queue_in.pop(timeout=5)
            if msg is None:
                continue
            if gap_fn is not None:
                await asyncio.sleep(gap_fn())
            try:
                sent = await self.handle(msg)
                log.info(f"published {msg['cluster_id']} -> {bool(sent)}")
            except Exception as e:
                log.error(f"publish fail: {e}")
                for admin in self.admin_ids:
                    try:
                        await self.bot.send_message(
                            admin, f"⚠️ خطا در انتشار: {e}"[:200])
                    except Exception:
                        pass
