"""ارسال اخبار به کاربرانِ مشترک — با کارت تصویری، چیپ وضعیت، زمان نسبی و فیلتر استان."""
from __future__ import annotations

import asyncio
import html
import logging
import re
from datetime import datetime
from zoneinfo import ZoneInfo

from aiogram import Bot
from aiogram.exceptions import (
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramRetryAfter,
)
from aiogram.types import BufferedInputFile, InlineKeyboardButton, InlineKeyboardMarkup

from .db import Database
from .extractor import NewsItem, detect_category
from .provinces import province_label

log = logging.getLogger(__name__)

TEHRAN = ZoneInfo("Asia/Tehran")
MAX_LEN = 4000
_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")

CATEGORY_LABEL = {
    "madrasa": "📚 مدارس",
    "daneshgah": "🎓 دانشگاه‌ها",
    "edari": "🏛 ادارات",
    "other": "",
}


def to_fa_digits(s: str) -> str:
    return s.translate(_DIGITS)


def _fmt_time() -> str:
    try:
        import jdatetime

        now = datetime.now(TEHRAN)
        jd = jdatetime.datetime.fromgregorian(datetime=now)
        return to_fa_digits(f"{jd.strftime('%Y/%m/%d - %H:%M')}")
    except Exception:  # noqa: BLE001
        return to_fa_digits(datetime.now(TEHRAN).strftime("%Y/%m/%d - %H:%M"))


def rel_time_fa(ts: str) -> str:
    """زمان نسبی فارسی: «۵ دقیقه پیش» / «۲ ساعت پیش» / «دیروز»."""
    try:
        dt = datetime.fromisoformat(ts).astimezone(TEHRAN)
    except Exception:  # noqa: BLE001
        return ""
    delta = datetime.now(TEHRAN) - dt
    mins = int(delta.total_seconds() // 60)
    if mins < 1:
        return "همین حالا"
    if mins < 60:
        return f"{to_fa_digits(str(mins))} دقیقه پیش"
    hours = mins // 60
    if hours < 24:
        return f"{to_fa_digits(str(hours))} ساعت پیش"
    days = hours // 24
    if days == 1:
        return "دیروز"
    return f"{to_fa_digits(str(days))} روز پیش"


def news_chip(item: NewsItem) -> tuple[str, str, str]:
    """(ایموجی، برچسب، رنگ) وضعیت خبر — برچسب اعتبار (شایعه/تکذیب) مقدم است."""
    rel = getattr(item, "reliability", "unverified")
    if rel == "denied":
        return ("✅", "تکذیب شد", "green")
    if rel == "rumor":
        return ("🟡", "شایعه / احتمال", "amber")
    t = item.text or ""
    if "فوری" in t:
        return ("🔴", "فوری", "red")
    if item.kind == "open":
        base = ("🟢", "دایر / بازگشایی", "green")
    else:
        base = ("🔴", "اعلام تعطیلی", "red")
    if rel == "confirmed":
        return (base[0], base[1] + " · تأیید رسمی", base[2])
    return base


def _title_of(item: NewsItem) -> str:
    if item.title:
        return item.title
    first = re.split(r"[.\n؛!]", item.text.strip(), maxsplit=1)[0]
    return first[:110] or "خبر جدید"


def format_news(item: NewsItem, ts: str = "") -> str:
    """قالب HTML غنی پیام خبر: چیپ + تیتر + نقل‌قول + متادیتا."""
    chip_emoji, chip_label, _c = news_chip(item)
    body = html.escape(item.text.strip())
    if len(body) > MAX_LEN:
        body = body[:MAX_LEN] + " …"
    title = html.escape(_title_of(item))

    rel = rel_time_fa(ts) if ts else ""
    meta = [f"📍 <b>استان:</b> {html.escape(province_label(item.provinces))}"]
    if getattr(item, "effect", None):
        meta.insert(0, f"🗓️ <b>تاریخ اثر:</b> {html.escape('، '.join(item.effect))}")
    if getattr(item, "levels", None):
        from .extractor import detect_levels  # noqa: F401

        _lv = {"pre": "پیش‌دبستانی", "elem": "ابتدایی", "middle": "متوسطهٔ اول",
               "high": "متوسطهٔ دوم"}
        meta.insert(0, f"🎓 <b>مقاطع:</b> {html.escape('، '.join(_lv.get(l, l) for l in item.levels))}")
    if item.cities:
        meta.insert(0, f"🏙️ <b>شهر:</b> {html.escape('، '.join(item.cities[:4]))}")
    cat = CATEGORY_LABEL.get(item.category, "")
    if cat:
        meta.insert(0, f"🗂 <b>نوع:</b> {cat}")
    clock = f"🕐 <b>ساعت:</b> {_fmt_time()}"
    if rel:
        clock += f" — {rel}"
    meta.append(clock)
    if item.source:
        meta.append(f"🗞 <b>منبع:</b> {html.escape(item.source)}")
    if item.url:
        meta.append(f'🔗 <a href="{html.escape(item.url, quote=True)}">متن کامل خبر</a>')

    quote = f"<blockquote expandable>{body}</blockquote>"
    urgent_line = "⚡ <b>فوری</b> — " if getattr(item, "urgent", False) else ""
    return (
        f"{urgent_line}{chip_emoji} <b>{chip_label}</b>\n\n"
        f"<b>{title}</b>\n\n"
        f"{quote}\n\n"
        f"━━━━━━━━━━━━━━\n" + "\n".join(meta) + "\n" +
        f"━━━━━━━━━━━━━━\n🤖 @Akhbareetatil_bot"
    )


def format_news_caption(item: NewsItem, ts: str = "") -> str:
    """کپشن فشرده (≤۱۰۲۴) برای زیر کارت تصویری."""
    chip_emoji, chip_label, _c = news_chip(item)
    title = html.escape(_title_of(item))
    rel = rel_time_fa(ts) if ts else ""
    clock = f"🕐 {_fmt_time()}" + (f" — {rel}" if rel else "")
    lines = [
        (f"⚡ <b>فوری</b> — " if getattr(item, "urgent", False) else "") + f"{chip_emoji} <b>{chip_label}</b>",
        f"<b>{title}</b>",
        "",
        f"📍 {html.escape(province_label(item.provinces))} | {clock}",
    ]
    if item.source:
        lines.append(f"🗞 {html.escape(item.source)}")
    if item.url:
        lines.append(f'🔗 <a href="{html.escape(item.url, quote=True)}">متن کامل خبر</a>')
    lines += ["", "🤖 @Akhbareetatil_bot"]
    out = "\n".join(lines)
    return out[:1020] + "…" if len(out) > 1024 else out


def make_news_card(item: NewsItem, ts: str = "") -> bytes | None:
    """کارت تصویری خبر؛ در صورت خطا None تا پیام متنی جایگزین شود."""
    try:
        from . import cardgen

        chip_emoji, chip_label, color = news_chip(item)
        return cardgen.make_card(
            title=_title_of(item),
            province=province_label(item.provinces) or "سراسر ایران",
            source=(item.source or "")[:40],
            time_str=to_fa_digits(datetime.now(TEHRAN).strftime("%H:%M")),
            chip_text=chip_label,
            chip_color={"red": "red", "green": "green", "amber": "amber"}.get(color, "red"),
            body=item.text.strip(),
        )
    except Exception as e:  # noqa: BLE001
        log.warning("card generation failed: %s", e)
        return None


def _user_matches(user_provinces: str, user_cities: set[str], item: NewsItem) -> bool:
    if user_provinces == "all" and not user_cities:
        return True
    # خبر سراسری (بدون استان مشخص) به همه می‌رسد
    if not item.provinces:
        return True
    selected = set(p for p in user_provinces.split(",") if p)
    if selected & set(item.provinces):
        return True
    if user_cities and (user_cities & set(item.cities or [])):
        return True
    return False


async def deliver(bot: Bot, db: Database, item: NewsItem, news_id: int,
                  only_user: int | None = None, ts: str = "",
                  channel: str | None = None) -> int:
    """خبر را برای مشترکان واجد شرایط می‌فرستد (کارت تصویری برای تعطیلی)؛ تعداد ارسال موفق."""
    text = format_news(item, ts)
    caption = format_news_caption(item, ts)
    card = make_news_card(item, ts) if item.kind == "closure" else None
    vote_kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ خبر درست بود", callback_data=f"vote:ok:{news_id}")],
        [InlineKeyboardButton(text="❌ خبر درست نبود", callback_data=f"vote:no:{news_id}")],
    ])

    # ارسال به کانال رسمی اخبار (در صورت تنظیم)
    if channel and only_user is None:
        try:
            if card:
                await bot.send_photo(channel, BufferedInputFile(card, filename="news.png"),
                                     caption=caption, parse_mode="HTML")
            else:
                await bot.send_message(channel, text, parse_mode="HTML")
        except Exception as e:  # noqa: BLE001
            log.warning("channel post failed: %s", e)

    users = await db.get_active_users()
    sent = 0
    for u in users:
        uid = u["user_id"]
        if only_user is not None and uid != only_user:
            continue
        city_raw = await db.get_setting(f"cities:{uid}") or ""
        user_cities = set(c.strip() for c in city_raw.split(",") if c.strip())
        if not _user_matches(u["provinces"], user_cities, item):
            continue
        if card:
            ok = await _send_photo_safe(bot, uid, card, caption, reply_markup=vote_kb)
            if not ok:
                ok = await _send_safe(bot, uid, text, has_url=bool(item.url),
                                      reply_markup=vote_kb)
        else:
            ok = await _send_safe(bot, uid, text, has_url=bool(item.url),
                                  reply_markup=vote_kb)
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


async def _send_safe(bot: Bot, user_id: int, text: str, has_url: bool = False,
                     reply_markup=None) -> bool:
    preview = {"prefer_large_media": True} if has_url else {"is_disabled": True}
    for attempt in range(3):
        try:
            await bot.send_message(user_id, text, parse_mode="HTML",
                                   link_preview_options=preview,
                                   reply_markup=reply_markup)
            return True
        except TelegramRetryAfter as e:
            log.warning("flood wait %ss for %s", e.value, user_id)
            await asyncio.sleep(e.value + 1)
        except (TelegramForbiddenError, TelegramBadRequest) as e:
            log.info("deactivating user %s (%s)", user_id, e)
            return False
        except Exception as e:  # noqa: BLE001
            log.error("send to %s failed: %s", user_id, e)
            await asyncio.sleep(1)
    return False


async def _send_photo_safe(bot: Bot, user_id: int, png: bytes, caption: str,
                           reply_markup=None) -> bool:
    for attempt in range(3):
        try:
            await bot.send_photo(
                user_id,
                BufferedInputFile(png, filename="news.png"),
                caption=caption, parse_mode="HTML",
                reply_markup=reply_markup)
            return True
        except TelegramRetryAfter as e:
            log.warning("flood wait %ss for %s", e.value, user_id)
            await asyncio.sleep(e.value + 1)
        except (TelegramForbiddenError, TelegramBadRequest) as e:
            log.info("photo send failed for %s (%s)", user_id, e)
            return False
        except Exception as e:  # noqa: BLE001
            log.error("photo send to %s failed: %s", user_id, e)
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
