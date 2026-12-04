"""خلاصهٔ شامگاهی «فردا» + وضعیت فردا/امروز کاربر."""
from __future__ import annotations

import asyncio
import html
import logging
import os
from datetime import datetime
from zoneinfo import ZoneInfo

from aiogram import Bot
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from .db import Database
from .extractor import detect_category
from .provinces import detect_cities

log = logging.getLogger(__name__)
TEHRAN = ZoneInfo("Asia/Tehran")
DIGEST_HOUR = int(os.environ.get("DIGEST_HOUR", "20") or 20)
MORNING_HOUR = int(os.environ.get("MORNING_HOUR", "7") or 7)

CATEGORY_LABEL = {
    "madrasa": "📚 مدارس",
    "daneshgah": "🎓 دانشگاه‌ها",
    "edari": "🏛 ادارات",
    "other": "🏢 سایر",
}

MINIAPP_URL = "https://kamiyabhalakoi-cyber.github.io/closure-bot/miniapp.html"

STATUS_KB = InlineKeyboardMarkup(inline_keyboard=[
    [InlineKeyboardButton(text="🔮 وضعیت فردا", callback_data="tomorrow")],
    [InlineKeyboardButton(text="🗺️ نقشهٔ تعطیلی ایران", web_app={"url": MINIAPP_URL})],
])


def _short(text: str, n: int = 90) -> str:
    t = " ".join((text or "").split())
    return t[:n] + "…" if len(t) > n else t


def _row_matches(row, provinces: set[str], cities: set[str]) -> bool:
    """آیا این ردیف خبر به فیلتر کاربر می‌خورد؟"""
    row_provs = set(p for p in (row["provinces"] or "").split(",") if p)
    if provinces and row_provs and provinces & row_provs:
        return True
    if cities:
        found = detect_cities(row["text"] or "")
        if cities & {c for c, _p in found}:
            return True
    # کاربر «همهٔ ایران»: هر خبری
    if not provinces and not cities:
        return True
    # خبر سراسری بدون استان
    if not row_provs and provinces:
        return True
    return False


def build_status(rows, provinces: set[str], cities: set[str], weather=None) -> str:
    """وضعیت امروز/فردا بر اساس اخبار ۲۴ ساعت اخیر کاربر."""
    from .provinces import PROVINCE_NAMES

    matched = [r for r in rows if _row_matches(r, provinces, cities)]
    closed = [r for r in matched if r["kind"] == "closure"]
    opened = [r for r in matched if r["kind"] != "closure"]

    parts = ["🔮 <b>وضعیت فردا / امروز</b>", ""]

    # پیش‌بینی هواشناسی — احتمال تعطیلی پیش از اعلام رسمی
    if weather:
        risky = []
        scope = provinces or {p for p, w in weather.items() if w.get("risk") in ("high", "medium")}
        for p in sorted(scope):
            w = weather.get(p)
            if w and w.get("risk") in ("high", "medium") and w.get("reason"):
                risky.append((p, w))
        if risky:
            parts.append("🌤️ <b>پیش‌بینی احتمال تعطیلی فردا:</b>")
            for p, w in risky[:5]:
                icon = "🔴" if w["risk"] == "high" else "🟡"
                name = PROVINCE_NAMES.get(p, p)
                parts.append(f"  {icon} {html.escape(name)}: {html.escape(w['reason'])}")
            parts.append("")
    if closed:
        parts.append("🔴 <b>خبر تعطیلی:</b>")
        for r in closed[:5]:
            cat = CATEGORY_LABEL.get(detect_category(r["text"] or ""), "🏢 سایر")
            title = html.escape(_short(r["title"] or r["text"]))
            parts.append(f"  🔴 {cat} — {title}")
    if opened:
        parts.append("🟢 <b>خبر دایر بودن / بازگشایی:</b>")
        for r in opened[:4]:
            cat = CATEGORY_LABEL.get(detect_category(r["text"] or ""), "🏢 سایر")
            title = html.escape(_short(r["title"] or r["text"]))
            parts.append(f"  🟢 {cat} — {title}")
    if not closed and not opened:
        parts.append("⚪ فعلاً خبر جدیدی برای استان‌های شما ثبت نشده است.")
        parts.append("به‌محض اعلام، همین‌جا خبردار می‌شوی. 🔔")

    if cities:
        parts += ["", f"🏙️ <b>شهرهای من:</b> {html.escape('، '.join(sorted(cities)))}"]
    parts += ["", "━━━━━━━━━━━━━━", "🤖 @Akhbareetatil_bot"]
    return "\n".join(parts)


def build_digest(rows, provinces: set[str], cities: set[str], weather=None) -> str:
    """خلاصهٔ شامگاهی شخصی‌شده."""
    now = datetime.now(TEHRAN)
    body = build_status(rows, provinces, cities, weather)
    header = f"🌙 <b>خلاصهٔ شامگاهی {now.strftime('%Y/%m/%d')}</b>\nوضعیت فردا بر اساس پیگیری‌های شما:\n"
    return header + "\n" + body


async def maybe_send_daily_digest(bot: Bot, db: Database) -> int:
    """هر شب ساعت DIGEST_HOUR فقط یک‌بار؛ تعداد ارسال را برمی‌گرداند."""
    now = datetime.now(TEHRAN)
    if now.hour < DIGEST_HOUR:
        return 0
    key = f"digest:{now.date().isoformat()}"
    if await db.get_setting(key) == "1":
        return 0
    await db.set_setting(key, "1")
    rows = await db.recent_news(50)
    from .weather import fetch_weather_async

    weather = await fetch_weather_async()
    users = await db.get_active_users()
    sent = 0
    for u in users:
        prov = set(p for p in (u["provinces"] or "").split(",") if p)
        city_raw = await db.get_setting(f"cities:{u['user_id']}") or ""
        cities = set(c.strip() for c in city_raw.split(",") if c.strip())
        text = build_digest(rows, prov, cities, weather)
        try:
            await bot.send_message(u["user_id"], text, parse_mode="HTML",
                                   reply_markup=STATUS_KB)
            sent += 1
        except Exception as e:  # noqa: BLE001
            log.info("digest to %s failed: %s", u["user_id"], e)
        await asyncio.sleep(0.05)
    log.info("daily digest sent to %d users", sent)
    return sent


async def maybe_send_morning(bot: Bot, db: Database) -> int:
    """یادآوری صبحگاهی — هر روز صبح فقط یک‌بار."""
    now = datetime.now(TEHRAN)
    if now.hour < MORNING_HOUR or now.hour >= 12:
        return 0
    key = f"morning:{now.date().isoformat()}"
    if await db.get_setting(key) == "1":
        return 0
    await db.set_setting(key, "1")
    rows = await db.recent_news(50)
    from .weather import fetch_weather_async

    weather = await fetch_weather_async()
    users = await db.get_active_users()
    sent = 0
    for u in users:
        prov = set(p for p in (u["provinces"] or "").split(",") if p)
        city_raw = await db.get_setting(f"cities:{u['user_id']}") or ""
        cities = set(c.strip() for c in city_raw.split(",") if c.strip())
        text = "☀️ <b>صبح بخیر!</b>\nوضعیت امروز شما:\n\n" + build_status(rows, prov, cities, weather)
        try:
            await bot.send_message(u["user_id"], text, parse_mode="HTML",
                                   reply_markup=STATUS_KB)
            sent += 1
        except Exception as e:  # noqa: BLE001
            log.info("morning to %s failed: %s", u["user_id"], e)
        await asyncio.sleep(0.05)
    log.info("morning digest sent to %d users", sent)
    return sent


async def digest_loop(bot: Bot, db: Database) -> None:
    """حلقهٔ نظارت بر ارسال خلاصهٔ شامگاهی و یادآوری صبحگاهی."""
    while True:
        try:
            await maybe_send_daily_digest(bot, db)
            await maybe_send_morning(bot, db)
        except Exception as e:  # noqa: BLE001
            log.error("digest check failed: %s", e)
        await asyncio.sleep(60)
