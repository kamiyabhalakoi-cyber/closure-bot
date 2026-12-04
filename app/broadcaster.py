"""ارسال اخبار به کاربرانِ مشترک، با فیلتر استان و مدیریت محدودیت نرخ تلگرام."""
from __future__ import annotations

import asyncio
import html
import logging
from datetime import datetime
from zoneinfo import ZoneInfo

from aiogram import Bot
from aiogram.exceptions import (
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramRetryAfter,
)

from .db import Database
from .extractor import NewsItem
from .provinces import province_label

log = logging.getLogger(__name__)

TEHRAN = ZoneInfo("Asia/Tehran")
MAX_LEN = 4000


def _fmt_time() -> str:
    try:
        import jdatetime

        now = datetime.now(TEHRAN)
        jd = jdatetime.datetime.fromgregorian(datetime=now)
        return f"{jd.strftime('%Y/%m/%d - %H:%M')}"
    except Exception:
        return datetime.now(TEHRAN).strftime("%Y/%m/%d - %H:%M")


def format_news(item: NewsItem) -> str:
    """قالب پیام خبر برای ارسال به کاربران."""
    body = html.escape(item.text.strip())
    if len(body) > MAX_LEN:
        body = body[:MAX_LEN] + " …"

    parts = [f"<b>{item.label}</b>"]
    if item.title and item.title not in item.text:
        parts.append(f"<b>{html.escape(item.title)}</b>")
    parts.append(body)
    meta = [f"📍 <b>استان:</b> {html.escape(province_label(item.provinces))}"]
    if item.source:
        meta.append(f"🗞 <b>منبع:</b> {html.escape(item.source)}")
    meta.append(f"🕐 <b>ساعت:</b> {_fmt_time()}")
    if item.url:
        meta.append(f'🔗 <a href="{html.escape(item.url, quote=True)}">متن کامل خبر</a>')
    parts.append("━━━━━━━━━━━━━━\n" + "\n".join(meta) + "\n\n🤖 @Akhbareetatil_bot")
    return "\n\n".join(parts)


def _user_matches(user_provinces: str, item: NewsItem) -> bool:
    if user_provinces == "all":
        return True
    # خبر سراسری (بدون استان مشخص) به همه می‌رسد
    if not item.provinces:
        return True
    selected = set(p for p in user_provinces.split(",") if p)
    return bool(selected & set(item.provinces))


async def deliver(bot: Bot, db: Database, item: NewsItem, news_id: int,
                  only_user: int | None = None) -> int:
    """خبر را برای مشترکان واجد شرایط می‌فرستد؛ تعداد ارسال موفق را برمی‌گرداند."""
    text = format_news(item)
    users = await db.get_active_users()
    sent = 0
    for u in users:
        uid = u["user_id"]
        if only_user is not None and uid != only_user:
            continue
        if not _user_matches(u["provinces"], item):
            continue
        ok = await _send_safe(bot, uid, text)
        if ok:
            sent += 1
            await db.mark_sent(uid, news_id)
        elif not await _user_exists(bot, uid):
            await db.deactivate_user(uid)
        await asyncio.sleep(0.05)  # نرخ امن (~20 پیام/ثانیه)
    log.info("news delivered to %d/%d users", sent, len(users))
    return sent


async def _user_exists(bot: Bot, user_id: int) -> bool:
    """آیا کاربر هنوز در دسترس است (ربات را بلاک نکرده)؟"""
    try:
        await bot.get_chat(user_id)
        return True
    except Exception:  # noqa: BLE001
        return False


async def _send_safe(bot: Bot, user_id: int, text: str) -> bool:
    for attempt in range(3):
        try:
            await bot.send_message(user_id, text, parse_mode="HTML",
                                   link_preview_options={"is_disabled": True})
            return True
        except TelegramRetryAfter as e:
            log.warning("flood wait %ss for %s", e.value, user_id)
            await asyncio.sleep(e.value + 1)
        except (TelegramForbiddenError, TelegramBadRequest) as e:
            # کاربر ربات را بلاک کرده یا چت حذف شده
            log.info("deactivating user %s (%s)", user_id, e)
            return False
        except Exception as e:  # noqa: BLE001
            log.error("send to %s failed: %s", user_id, e)
            await asyncio.sleep(1)
    return False


async def broadcast_raw(bot: Bot, db: Database, text: str) -> int:
    """ارسال متن خام ادمین برای همهٔ کاربران فعال."""
    body = html.escape(text)
    body = f"<b>📢 اطلاعیه</b>\n\n{body}\n\n🕐 {_fmt_time()}"
    users = await db.get_active_users()
    sent = 0
    for u in users:
        if await _send_safe(bot, u["user_id"], body):
            sent += 1
        await asyncio.sleep(0.05)
    return sent
