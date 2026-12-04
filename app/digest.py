"""خلاصهٔ شامگاهی «فردا» + وضعیت فردا/امروز کاربر."""
from __future__ import annotations

import asyncio
import html
import logging
import os
from datetime import datetime, timedelta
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


def verif_kb(date8: str) -> InlineKeyboardMarkup:
    """کیبورد نظرسنجی «آیا واقعاً تعطیل بود؟» — تاریخ YYYYMMDD."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ بله، تعطیل بود", callback_data=f"verif:{date8}:y"),
         InlineKeyboardButton(text="❌ خیر، دایر بود", callback_data=f"verif:{date8}:n")],
    ])


def build_weekly_summary(rows: list[dict], verif: dict | None = None) -> str:
    """📊 گزارش آماری هفته — خروجی متنی خالص (تست‌پذیر)."""
    from collections import Counter

    from .provinces import PROVINCE_NAMES

    by_prov: Counter = Counter()
    by_kind: Counter = Counter()
    for r in rows:
        by_kind[r.get("kind") or "?"] += 1
        for p in (r.get("provinces") or "").split(","):
            if p:
                by_prov[p] += 1
    top = "، ".join(
        f"{PROVINCE_NAMES.get(p, p)} ({c})" for p, c in by_prov.most_common(5)
    ) or "—"
    lines = [
        "📊 <b>گزارش هفتگی تعطیلی‌ها</b>",
        "",
        f"📰 کل اخبار هفته: <b>{len(rows)}</b>",
        f"🔴 تعطیلی: <b>{by_kind.get('closure', 0)}</b> | ✅ گشایش/دایر: <b>{by_kind.get('open', 0)}</b>",
        f"🏆 پرخبرترین استان‌ها: {top}",
    ]
    if verif:
        yes, no = int(verif.get("yes", 0)), int(verif.get("no", 0))
        total = yes + no
        if total:
            lines.append(f"❓ نظرسنجی تعطیلی: <b>{total}</b> رأی — {yes} بله / {no} خیر")
    lines += ["", "🤖 @Akhbareetatil_bot"]
    return "\n".join(lines)


async def maybe_send_weekly_report(bot: Bot, db: Database) -> int:
    """گزارش هفتگی — جمعه‌ها ساعت ۱۰، یک‌بار در هفته."""
    now = datetime.now(TEHRAN)
    if now.weekday() != 4 or now.hour < 10:
        return 0
    iso = now.isocalendar()
    key = f"weekly:{iso[0]}-{iso[1]:02d}"
    if await db.get_setting(key) == "1":
        return 0
    await db.set_setting(key, "1")
    rows = await db.recent_news(120)
    from .provinces import PROVINCE_NAMES  # noqa: F401

    verif: dict = {"yes": 0, "no": 0}
    for i in range(1, 8):
        d8 = (now.date() - timedelta(days=i)).strftime("%Y%m%d")
        verif["yes"] += int((await db.get_setting(f"verifc:{d8}:y")) or 0)
        verif["no"] += int((await db.get_setting(f"verifc:{d8}:n")) or 0)
    users = await db.get_active_users()
    sent = 0
    for u in users:
        text = build_weekly_summary(rows, verif)
        try:
            await bot.send_message(u["user_id"], text, parse_mode="HTML")
            sent += 1
        except Exception as e:  # noqa: BLE001
            log.info("weekly to %s failed: %s", u["user_id"], e)
        await asyncio.sleep(0.05)
    log.info("weekly report sent to %d users", sent)
    return sent


async def maybe_send_daily_digest(bot: Bot, db: Database) -> int:
    """خلاصهٔ شامگاهی — ساعت دلخواه هر کاربر (پیش‌فرض DIGEST_HOUR) فقط یک‌بار در روز."""
    now = datetime.now(TEHRAN)
    users = await db.get_active_users()
    due = []
    for u in users:
        hour_raw = await db.get_setting(f"digest_hour:{u['user_id']}") or ""
        try:
            hour = int(hour_raw) if hour_raw else DIGEST_HOUR
        except ValueError:
            hour = DIGEST_HOUR
        if now.hour == hour:
            due.append(u)
    if not due:
        return 0
    rows = await db.recent_news(50)
    from .weather import fetch_weather_async

    weather = await fetch_weather_async()
    sent = 0
    for u in due:
        key = f"digest:{now.date().isoformat()}:{u['user_id']}"
        if await db.get_setting(key) == "1":
            continue
        await db.set_setting(key, "1")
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
        yday = (now.date() - timedelta(days=1)).isoformat()
        kb = STATUS_KB
        if any(str(r.get("ts") or "")[:10] == yday and r.get("kind") == "closure" for r in rows):
            text += ("\n\n❓ <b>آیا دیروز واقعاً تعطیل بود؟</b>\n"
                     "نظرت به سنجش دقت پیش‌بینی‌ها و خبرها کمک می‌کند.")
            kb = verif_kb(yday.replace("-", ""))
        try:
            await bot.send_message(u["user_id"], text, parse_mode="HTML",
                                   reply_markup=kb)
            sent += 1
        except Exception as e:  # noqa: BLE001
            log.info("morning to %s failed: %s", u["user_id"], e)
        await asyncio.sleep(0.05)
    log.info("morning digest sent to %d users", sent)
    return sent


async def maybe_send_reminders(bot: Bot, db: Database) -> int:
    """⏰ ارسال یادآوری‌های شخصی سررسیده."""
    from .reminders import deserialize, is_due, serialize

    users = await db.get_active_users()
    sent = 0
    for u in users:
        uid = u["user_id"]
        key = f"reminds:{uid}"
        items = deserialize(await db.get_setting(key))
        if not items:
            continue
        due = [r for r in items if is_due(r)]
        if not due:
            continue
        keep = [r for r in items if not is_due(r)]
        await db.set_setting(key, serialize(keep))
        for r in due:
            try:
                await bot.send_message(uid, f"⏰ <b>یادآوری!</b>\n📌 {html.escape(r['text'])}",
                                       parse_mode="HTML")
                sent += 1
            except Exception as e:  # noqa: BLE001
                log.info("reminder to %s failed: %s", uid, e)
            await asyncio.sleep(0.05)
    return sent


async def digest_loop(bot: Bot, db: Database) -> None:
    """حلقهٔ نظارت بر ارسال خلاصهٔ شامگاهی و یادآوری صبحگاهی."""
    while True:
        try:
            await maybe_send_daily_digest(bot, db)
            await maybe_send_morning(bot, db)
            await maybe_send_weekly_report(bot, db)
            await maybe_send_reminders(bot, db)
        except Exception as e:  # noqa: BLE001
            log.error("digest check failed: %s", e)
        await asyncio.sleep(60)
