"""هندلرهای ربات تلگرام (aiogram 3): اشتراک، انتخاب استان، اخبار و دستورات ادمین."""
from __future__ import annotations

import html
import logging
from datetime import datetime
from zoneinfo import ZoneInfo

from aiogram import F, Router
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import (
    BotCommand,
    BufferedInputFile,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    WebAppInfo,
)

from .broadcaster import broadcast_raw, to_fa_digits
from .pipeline import NewsPipeline
from .provinces import PROVINCE_NAMES, province_label

log = logging.getLogger(__name__)
TEHRAN = ZoneInfo("Asia/Tehran")

# نشانی مینی‌اپ نقشهٔ تعطیلی (GitHub Pages — با Content-Type درست text/html)
MINIAPP_URL = "https://kamiyabhalakoi-cyber.github.io/closure-bot/miniapp.html"

# آیکون سفارشی دکمه‌ها (قابلیت Bot API 9.4) — برای فعال‌سازی نیاز به
# پرمیوم تلگرام یا یوزرنیم Fragment مالک ربات است؛ کلیدها را اینجا بگذارید:
#   BUTTON_ICONS = {"latest": "5368324170871183274"}
BUTTON_ICONS: dict[str, str] = {}

router = Router(name="user")
admin_router = Router(name="admin")


async def _ensure_user_mw(handler, event, data):
    """هر تعاملی (پیام/دکمه) کاربر را ثبت می‌کند؛ /stop بعداً غیرفعالش می‌کند."""
    db = data.get("db")
    user = getattr(event, "from_user", None)
    if db is not None and user is not None:
        await db.ensure_user(user.id)
    return await handler(event, data)


router.message.outer_middleware(_ensure_user_mw)
router.callback_query.outer_middleware(_ensure_user_mw)
admin_router.message.outer_middleware(_ensure_user_mw)

# انتخاب‌های موقت استان کاربران تا زمان «ذخیره»
_pending: dict[int, set[str]] = {}
_trade_waiting: set[int] = set()

COMMANDS = [
    BotCommand(command="start", description="عضویت و شروع دریافت اعلان‌ها"),
    BotCommand(command="myregion", description="انتخاب استان‌های من"),
    BotCommand(command="mycity", description="انتخاب شهر من (فیلتر شهری)"),
    BotCommand(command="latest", description="آخرین اخبار تعطیلی"),
    BotCommand(command="tomorrow", description="وضعیت فردا/امروز"),
    BotCommand(command="search", description="جست‌وجو در اخبار"),
    BotCommand(command="invite", description="دعوت دوستان + لینک اختصاصی"),
    BotCommand(command="stop", description="لغو اشتراک اعلان‌ها"),
    BotCommand(command="trade", description="ارزیابی پلن معاملاتی با داده‌های خودت"),
    BotCommand(command="trade_cancel", description="لغو دریافت دادهٔ تحلیل بازار"),
    BotCommand(command="help", description="راهنما"),
]

def welcome_text(name: str) -> str:
    return f"""🛑 <b>اخبار تعطیلی ایران</b>

سلام <b>{html.escape(name)}</b>! 👋
از این پس هر تعطیلی‌ای که برای مدارس، دانشگاه‌ها و ادارات اعلام شود، <b>لحظه‌به‌لحظه</b> برایت می‌فرستم.

━━━━━━━━━━━━━━
🔴 اعلان تعطیلی و غیرحضوری شدن
✅ اطلاع از بازگشایی و دایر بودن
📍 فیلتر بر اساس استان‌های خودت
🕐 پایش خبرگزاری‌ها و کانال‌های معتبر
━━━━━━━━━━━━━━

👇 برای شروع، یکی از گزینه‌ها را بزن:"""


HELP_TEXT = """ℹ️ <b>راهنما — اخبار تعطیلی ایران 🛑</b>

━━━━━━━━━━━━━━
<b>🔹 دستورهای اصلی</b>
<code>/start</code> — عضویت و فعال‌سازی اعلان‌ها
<code>/myregion</code> — 📍 انتخاب استان‌های مورد نظرت
<code>/mycity نام شهر</code> — 🏙️ اعلان فقط برای شهر خودت (مثلاً: <code>/mycity نیشابور</code>)
<code>/latest</code> — 📰 آخرین اخبار ثبت‌شده
<code>/tomorrow</code> — 🔮 وضعیت فردا/امروز بر اساس فیلتر شما
<code>/search متن</code> — 🔍 جست‌وجو در آرشیو اخبار
<code>/invite</code> — 🎁 لینک دعوت دوستان + رتبه‌بندی
<code>/trade</code> — 📈 ارزیابی پلن معامله با داده‌های خودت
<code>/trade_cancel</code> — لغو دریافت دادهٔ تحلیل
<code>/remind ساعت متن</code> — ⏰ یادآوری شخصی (مثلاً: <code>/remind 07:30 کیف مدرسه</code>)
<code>/stop</code> — 🔕 توقف اعلان‌ها

<b>🔹 نکته</b>
📍 می‌توانی لوکیشن خودت را بفرستی تا استانت <b>خودکار</b> شناسایی و تنظیم شود!
📸 عکس اطلاعیه/اسکرین‌شات را بفرست — متنش را می‌خوانم، تحلیل و ثبت می‌کنم!

<b>🔹 نقشهٔ زندهٔ تعطیلی</b>
از دکمهٔ «🗺️ نقشهٔ تعطیلی ایران» در منوی اصلی، وضعیت لحظه‌ای استان‌ها را روی نقشه ببین.

<b>🔹 منابع خبر</b>
خبرگزاری‌ها (ایسنا، باشگاه خبرنگاران، مهر، ایرنا، …) + کانال‌های تلگرامی معتبر

<b>🔹 نکته</b>
تصمیم نهایی تعطیلی را همیشه آموزش‌وپرورش/استانداری اعلام می‌کند؛ این ربات فقط اطلاع‌رسان است.

━━━━━━━━━━━━━━
<b>🛡 دستورات ادمین</b>
<code>/post متن</code> — ارسال اطلاعیه برای همه
<code>/inject متن</code> — ارسال متن به‌عنوان خبر
<code>/stats</code> — آمار | <code>/channels</code> — کانال‌های زیر نظر
<code>/addchannel</code> / <code>/removechannel</code> — مدیریت کانال‌ها
"""

MAIN_KB = InlineKeyboardMarkup(inline_keyboard=[
    [InlineKeyboardButton(text="📢 اعلان همهٔ ایران", callback_data="sub_all", style="success")],
    [InlineKeyboardButton(text="📰 آخرین اخبار", callback_data="latest", style="primary"),
     InlineKeyboardButton(text="🔮 وضعیت فردا", callback_data="tomorrow")],
    [InlineKeyboardButton(text="🗺️ نقشهٔ تعطیلی ایران",
                          web_app=WebAppInfo(url=MINIAPP_URL))],
    [InlineKeyboardButton(text="📍 انتخاب استان من", callback_data="rg_open"),
     InlineKeyboardButton(text="🏙 شهر من", callback_data="mycity_open")],
    [InlineKeyboardButton(text="⏰ ساعت خلاصهٔ شامگاهی", callback_data="hour_open")],
    [InlineKeyboardButton(text="ℹ️ راهنما", callback_data="help")],
    [InlineKeyboardButton(text="🔕 توقف اعلان‌ها", callback_data="stop", style="danger")],
])


def regions_kb(selected: set[str]) -> InlineKeyboardMarkup:
    keys = sorted(PROVINCE_NAMES, key=lambda k: PROVINCE_NAMES[k])
    rows: list[list[InlineKeyboardButton]] = []
    row: list[InlineKeyboardButton] = []
    for k in keys:
        mark = "✅" if k in selected else "⬜"
        row.append(InlineKeyboardButton(
            text=f"{mark} {PROVINCE_NAMES[k]}", callback_data=f"rg:{k}"))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([
        InlineKeyboardButton(text="✅ ذخیره", callback_data="rg:save", style="success"),
        InlineKeyboardButton(text="📢 همهٔ ایران", callback_data="rg:all", style="primary"),
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _is_admin(user_id: int, admin_ids: set[int]) -> bool:
    return user_id in admin_ids


def _fmt_row_time(ts: str) -> str:
    try:
        dt = datetime.fromisoformat(ts).astimezone(TEHRAN)
        return dt.strftime("%m/%d %H:%M")
    except Exception:
        return ts


async def _add_llm_review(report: str, metrics: dict, user_id: int) -> str:
    """Optional LLM commentary; the deterministic report is never modified."""
    from .llm import review_trade

    note = await review_trade(metrics, user_id=user_id)
    if not note:
        return report
    return ("🧠 <b>بازبینی کمکی LLM (غیرتصمیم‌گیر):</b>\n"
            f"{html.escape(note)}\n\n{report}")


# ===================== کاربران =====================

@router.message(CommandStart())
async def cmd_start(message: Message, db, pipeline, admin_ids, command: CommandObject = None):
    await db.upsert_user(message.from_user.id, "all")
    # لینک دعوت دوستان: /start ref_<user_id>
    args = ((command.args if command else "") or "").strip()
    if args.startswith("ref_"):
        inviter = args[4:].strip()
        if inviter.isdigit() and int(inviter) != message.from_user.id:
            try:
                cur = int((await db.get_setting(f"invites:{inviter}")) or "0")
                await db.set_setting(f"invites:{inviter}", str(cur + 1))
                await db.set_setting(f"invitedby:{message.from_user.id}", inviter)
            except Exception:  # noqa: BLE001
                pass
    name = message.from_user.first_name or "دوست عزیز"
    await message.answer("🛑")  # اموجی متحرک خوش‌آمد
    text = welcome_text(name)
    card = None
    try:
        from .cardgen import make_welcome_card

        card = make_welcome_card(message.from_user.first_name or "")
    except Exception as e:  # noqa: BLE001
        log.warning("welcome card failed: %s", e)
    if card:
        try:
            await message.answer_photo(
                BufferedInputFile(card, filename="welcome.png"),
                caption=text, reply_markup=MAIN_KB)
            return
        except Exception as e:  # noqa: BLE001
            log.warning("welcome photo failed: %s", e)
    await message.answer(text, reply_markup=MAIN_KB)


@router.callback_query(F.data == "sub_all")
async def cb_sub_all(callback: CallbackQuery, db):
    await db.upsert_user(callback.from_user.id, "all")
    _pending.pop(callback.from_user.id, None)
    await callback.answer("✅ اعلان همهٔ ایران فعال شد", show_alert=True)
    try:
        await callback.message.edit_text(
            "✅ عضویت فعال شد.\nاز این پس همهٔ اخبار تعطیلی سراسر ایران برایت ارسال می‌شود.\n\n"
            "📍 برای محدود کردن به استان خودت: /myregion",
            reply_markup=None)
    except Exception:
        pass


@router.callback_query(F.data == "help")
async def cb_help(callback: CallbackQuery):
    try:
        await callback.message.edit_text(HELP_TEXT, reply_markup=MAIN_KB)
    except Exception:
        await callback.message.answer(HELP_TEXT)
    await callback.answer()


@router.message(Command("help"))
async def cmd_help(message: Message):
    await message.answer(HELP_TEXT, reply_markup=MAIN_KB)


@router.message(Command("myregion"))
async def cmd_myregion(message: Message, db):
    user = await db.get_user(message.from_user.id)
    current = set()
    if user and user["provinces"] not in ("all", ""):
        current = set(user["provinces"].split(","))
    _pending[message.from_user.id] = current
    await message.answer(
        "📍 استان‌های مورد نظرت را انتخاب کن (چندتایی)، بعد «ذخیره» را بزن:\n"
        f"وضعیت فعلی: <b>{html.escape(province_label(sorted(current)) if current else 'همهٔ ایران')}</b>",
        reply_markup=regions_kb(current),
    )


@router.callback_query(F.data == "rg_open")
async def cb_rg_open(callback: CallbackQuery, db):
    user = await db.get_user(callback.from_user.id)
    current = set()
    if user and user["provinces"] not in ("all", ""):
        current = set(user["provinces"].split(","))
    _pending[callback.from_user.id] = current
    try:
        await callback.message.edit_text(
            "📍 استان‌های مورد نظرت را انتخاب کن (چندتایی)، بعد «ذخیره» را بزن:",
            reply_markup=regions_kb(current))
    except Exception:
        pass
    await callback.answer()


@router.callback_query(F.data.startswith("rg:"))
async def cb_region(callback: CallbackQuery, db):
    key = callback.data.split(":", 1)[1]
    uid = callback.from_user.id

    if key == "save":
        sel = sorted(_pending.pop(uid, set()))
        await db.set_user_provinces(uid, ",".join(sel) if sel else "all")
        label = province_label(sel) if sel else "همهٔ ایران"
        try:
            await callback.message.edit_text(
                f"✅ ذخیره شد.\nاز این پس فقط اخبار <b>{html.escape(label)}</b> برایت ارسال می‌شود.\n"
                "برای تغییر: /myregion",
                reply_markup=None)
        except Exception:
            pass
        await callback.answer("✅ ذخیره شد", show_alert=True)
        return

    if key == "all":
        _pending.pop(uid, None)
        await db.set_user_provinces(uid, "all")
        try:
            await callback.message.edit_text(
                "✅ عضویت «همهٔ ایران» فعال شد.", reply_markup=None)
        except Exception:
            pass
        await callback.answer("✅ همهٔ ایران", show_alert=True)
        return

    if key not in PROVINCE_NAMES:
        await callback.answer()
        return

    sel = _pending.setdefault(uid, set())
    if key in sel:
        sel.remove(key)
    else:
        sel.add(key)
    try:
        await callback.message.edit_reply_markup(reply_markup=regions_kb(sel))
    except Exception:
        pass
    await callback.answer()


async def _latest_text(db) -> str:
    rows = await db.recent_news(5)
    if not rows:
        return "هنوز خبری ثبت نشده است. به‌محض اعلام تعطیلی، اعلان دریافت می‌کنی. 🔔"
    parts = ["🕐 <b>آخرین اخبار ثبت‌شده:</b>\n"]
    for r in rows:
        emoji = "🔴" if r["kind"] == "closure" else "✅"
        txt = html.escape((r["text"] or "")[:120])
        prov = province_label([p for p in (r["provinces"] or "").split(",") if p])
        parts.append(f"{emoji} <b>{html.escape(prov)}</b> — {_fmt_row_time(r['ts'])}\n{txt}…\n")
    return "\n".join(parts)


@router.message(Command("trade"))
async def cmd_trade(message: Message, command: CommandObject):
    """دریافت JSON بازار و ارزیابی محافظه‌کارانهٔ پلن، بدون قیمت‌سازی."""
    from .trading import TradeDataError, analyze, schema_text

    uid = message.from_user.id
    raw = (command.args or "").strip()
    if not raw:
        _trade_waiting.add(uid)
        await message.answer(schema_text())
        return
    try:
        report, _metrics = analyze(raw)
    except TradeDataError as exc:
        _trade_waiting.add(uid)
        await message.answer(f"⚠️ داده قابل تحلیل نیست: {html.escape(str(exc))}\n\nبرای اصلاح، JSON را دوباره بفرست یا /trade_cancel بزن.")
        return
    _trade_waiting.discard(uid)
    await message.answer(await _add_llm_review(report, _metrics, uid))


@router.message(Command("trade_cancel"))
async def cmd_trade_cancel(message: Message):
    _trade_waiting.discard(message.from_user.id)
    await message.answer("✅ دریافت دادهٔ تحلیل لغو شد.")


@router.message(F.document)
async def msg_trade_json_document(message: Message):
    """پذیرش فایل JSON برای داده‌های OHLCV که از محدودیت متن تلگرام بزرگ‌ترند."""
    uid = message.from_user.id
    if uid not in _trade_waiting:
        return
    document = message.document
    if document.file_size and document.file_size > 256 * 1024:
        await message.answer("⚠️ فایل بیش از ۲۵۶ کیلوبایت است؛ فقط JSON فشردهٔ کندل‌ها را بفرست.")
        return
    if not (document.file_name or "").lower().endswith(".json"):
        await message.answer("⚠️ لطفاً فایل با پسوند .json بفرست.")
        return
    import io

    from .trading import TradeDataError, analyze

    try:
        remote = await message.bot.get_file(document.file_id)
        buffer = io.BytesIO()
        await message.bot.download_file(remote.file_path, destination=buffer)
        report, _metrics = analyze(buffer.getvalue().decode("utf-8"))
    except UnicodeDecodeError:
        await message.answer("⚠️ فایل باید JSON با کدگذاری UTF-8 باشد.")
        return
    except TradeDataError as exc:
        await message.answer(f"⚠️ داده قابل تحلیل نیست: {html.escape(str(exc))}\nفایل را اصلاح یا /trade_cancel بزن.")
        return
    _trade_waiting.discard(uid)
    await message.answer(await _add_llm_review(report, _metrics, uid))


@router.message(F.text & ~F.text.startswith("/"))
async def msg_trade_payload(message: Message):
    """متن بعد از /trade فقط برای همان کاربر به‌عنوان دادهٔ تحلیل مصرف می‌شود."""
    uid = message.from_user.id
    if uid not in _trade_waiting:
        return
    from .trading import TradeDataError, analyze

    try:
        report, _metrics = analyze(message.text or "")
    except TradeDataError as exc:
        await message.answer(
            f"⚠️ داده قابل تحلیل نیست: {html.escape(str(exc))}\n\n"
            "JSON را اصلاح و دوباره بفرست یا /trade_cancel بزن.")
        return
    _trade_waiting.discard(uid)
    await message.answer(await _add_llm_review(report, _metrics, uid))


@router.message(Command("latest"))
async def cmd_latest(message: Message, db):
    await message.answer(await _latest_text(db))


@router.callback_query(F.data == "latest")
async def cb_latest(callback: CallbackQuery, db):
    try:
        await callback.message.edit_text(await _latest_text(db), reply_markup=MAIN_KB)
    except Exception:
        await callback.message.answer(await _latest_text(db))
    await callback.answer()


async def _status_text(db, user_id: int) -> str:
    from .digest import build_status

    user = await db.get_user(user_id)
    prov = set()
    if user and user["provinces"] not in ("all", ""):
        prov = set(p for p in user["provinces"].split(",") if p)
    city_raw = await db.get_setting(f"cities:{user_id}") or ""
    cities = set(c.strip() for c in city_raw.split(",") if c.strip())
    rows = await db.recent_news(50)
    return build_status(rows, prov, cities)


@router.message(Command("tomorrow"))
async def cmd_tomorrow(message: Message, db):
    from .digest import STATUS_KB

    await message.answer(await _status_text(db, message.from_user.id),
                         reply_markup=STATUS_KB)


@router.callback_query(F.data == "tomorrow")
async def cb_tomorrow(callback: CallbackQuery, db):
    from .digest import STATUS_KB

    text = await _status_text(db, callback.from_user.id)
    try:
        await callback.message.edit_text(text, reply_markup=STATUS_KB)
    except Exception:
        await callback.message.answer(text, reply_markup=STATUS_KB)
    await callback.answer()


@router.message(Command("mycity"))
async def cmd_mycity(message: Message, command: CommandObject, db):
    from .provinces import CITY_TO_PROVINCE

    uid = message.from_user.id
    args = (command.args or "").replace("،", ",")
    if not args.strip():
        current = await db.get_setting(f"cities:{uid}") or ""
        cur = [c for c in current.split(",") if c]
        await message.answer(
            "🏙️ <b>شهرهای من</b>\n\n"
            f"وضعیت فعلی: <b>{html.escape('، '.join(cur) if cur else 'تنظیم نشده')}</b>\n\n"
            "برای انتخاب شهر، نام آن را بفرست:\n"
            "<code>/mycity نیشابور</code> یا چندتایی: <code>/mycity مشهد، نیشابور</code>\n\n"
            "💡 با انتخاب شهر، فقط اخبار همان شهر (و استان‌های انتخابی) برایت ارسال می‌شود.")
        return
    names = [a.strip() for a in args.split(",") if a.strip()]
    valid = [n for n in names if n in CITY_TO_PROVINCE]
    invalid = [n for n in names if n not in CITY_TO_PROVINCE]
    await db.set_setting(f"cities:{uid}", ",".join(valid))
    parts = [f"✅ <b>شهرها ذخیره شد:</b> {html.escape('، '.join(valid)) if valid else 'خالی'}"]
    if invalid:
        parts.append(f"⚠️ ناشناخته: {html.escape('، '.join(invalid))}")
    parts.append("\nبرای تغییر: /mycity | حذف همه: <code>/mycity پاک</code>")
    if valid == ["پاک"] or args.strip() == "پاک":
        await db.set_setting(f"cities:{uid}", "")
        await message.answer("🗑️ فیلتر شهری پاک شد.")
        return
    await message.answer("\n".join(parts))


@router.message(Command("stop"))
async def cmd_stop(message: Message, db):
    await db.deactivate_user(message.from_user.id)
    await message.answer(
        "🔕 اعلان‌ها متوقف شد.\nبرای فعال‌سازی دوباره: /start")


@router.callback_query(F.data == "stop")
async def cb_stop(callback: CallbackQuery, db):
    await db.deactivate_user(callback.from_user.id)
    try:
        await callback.message.edit_text(
            "🔕 اعلان‌ها متوقف شد.\nبرای فعال‌سازی دوباره: /start",
            reply_markup=None)
    except Exception:
        await callback.message.answer("🔕 اعلان‌ها متوقف شد.\nبرای فعال‌سازی دوباره: /start")
    await callback.answer("🔕 اعلان‌ها متوقف شد", show_alert=True)


@router.callback_query(F.data.startswith("vote:"))
async def cb_vote(callback: CallbackQuery, db):
    try:
        _tag, v, nid = callback.data.split(":")
        await db.record_vote(int(nid), callback.from_user.id, v)
        ok, no = await db.vote_counts(int(nid))
        await callback.answer(f"✅ رأی ثبت شد ({to_fa_digits(str(ok + no))} رأی)")
    except Exception:  # noqa: BLE001
        await callback.answer()


@router.callback_query(F.data.startswith("verif:"))
async def cb_verif(callback: CallbackQuery, db):
    """نظرسنجی «آیا واقعاً تعطیل بود؟» — verif:{YYYYMMDD}:{y|n}."""
    try:
        _tag, date8, ans = callback.data.split(":")
        uid = callback.from_user.id
        prev = await db.get_setting(f"verif:{date8}:{uid}")
        if prev == ans:
            await callback.answer("قبلاً ثبت کرده‌ای ✅")
            return
        if prev in ("y", "n"):
            await db.set_setting(f"verifc:{date8}:{prev}",
                                 str(max(0, int((await db.get_setting(f"verifc:{date8}:{prev}")) or 0) - 1)))
        await db.set_setting(f"verif:{date8}:{uid}", ans)
        await db.set_setting(f"verifc:{date8}:{ans}",
                             str(int((await db.get_setting(f"verifc:{date8}:{ans}")) or 0) + 1))
        label = "✅ بله، تعطیل بود" if ans == "y" else "❌ خیر، دایر بود"
        await callback.answer(f"ثبت شد: {label}\nممنون! 💛")
        try:
            await callback.message.edit_reply_markup(reply_markup=None)
        except Exception:  # noqa: BLE001
            pass
    except Exception:  # noqa: BLE001
        await callback.answer()


@router.callback_query(F.data == "mycity_open")
async def cb_mycity_open(callback: CallbackQuery, db):
    uid = callback.from_user.id
    current = await db.get_setting(f"cities:{uid}") or ""
    cur = [c for c in current.split(",") if c]
    await callback.message.answer(
        "🏙️ <b>شهرهای من</b>\n\n"
        f"وضعیت فعلی: <b>{html.escape('، '.join(cur) if cur else 'تنظیم نشده')}</b>\n\n"
        "نام شهر را بفرست: <code>/mycity نیشابور</code>\n"
        "چندتایی: <code>/mycity مشهد، نیشابور</code> | حذف: <code>/mycity پاک</code>")
    await callback.answer()


@router.callback_query(F.data == "hour_open")
async def cb_hour_open(callback: CallbackQuery, db):
    uid = callback.from_user.id
    cur = await db.get_setting(f"digest_hour:{uid}") or "20"
    rows_kb = []
    for start in (17, 20):
        rows_kb.append([
            InlineKeyboardButton(
                text=(f"🕘 {to_fa_digits(str(h))}" if str(h) == cur else f"{to_fa_digits(str(h))}:۰۰"),
                callback_data=f"hr:{h}") for h in range(start, start + 3)])
    await callback.message.answer(
        "⏰ <b>ساعت دریافت خلاصهٔ شامگاهی</b>\n\n"
        f"ساعت فعلی: <b>{to_fa_digits(cur)}</b>\nساعت دلخواهت را انتخاب کن:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows_kb))
    await callback.answer()


@router.callback_query(F.data.startswith("hr:"))
async def cb_hour(callback: CallbackQuery, db):
    try:
        h = int(callback.data.split(":")[1])
        if not 0 <= h <= 23:
            raise ValueError
        await db.set_setting(f"digest_hour:{callback.from_user.id}", str(h))
        await callback.answer(f"✅ خلاصهٔ شامگاهی هر روز ساعت {to_fa_digits(str(h))}")
        try:
            await callback.message.edit_text(
                f"⏰ ساعت خلاصهٔ شامگاهی: <b>{to_fa_digits(str(h))}:۰۰</b> تنظیم شد.",
                reply_markup=None)
        except Exception:  # noqa: BLE001
            pass
    except Exception:  # noqa: BLE001
        await callback.answer()


@router.message(F.photo)
async def msg_photo(message: Message, db, pipeline):
    """📸 تحلیل عکس اطلاعیه — OCR + تحلیل ساختاریافته + ثبت خبر."""
    import io as _io

    from .extractor import extract
    from .ocr import extract_text_from_image

    photo = message.photo[-1]
    buf = _io.BytesIO()
    file = await message.bot.get_file(photo.file_id)
    await message.bot.download_file(file.file_path, buf)
    text = extract_text_from_image(buf.getvalue()) or (message.caption or "").strip()
    if not text:
        await message.answer(
            "⚠️ متنی در تصویر خوانده نشد.\n"
            "💡 عکس واضح‌تر بفرست یا متن را به‌صورت caption زیر عکس بنویس.")
        return
    from .provinces import detect_cities, province_label

    item = extract(text, source="عکس کاربر")
    lines = ["📸 <b>تحلیل تصویر:</b>", f"<blockquote expandable>{html.escape(text[:600])}</blockquote>", ""]
    if item:
        _lv = {"pre": "پیش‌دبستانی", "elem": "ابتدایی", "middle": "متوسطهٔ اول", "high": "متوسطهٔ دوم"}
        lines += [
            f"🔹 نوع: {item.label}",
            f"📍 استان: {html.escape(province_label(item.provinces))}",
            f"🗂 دسته: {item.category}",
        ]
        if item.cities:
            lines.append(f"🏙️ شهر: {html.escape('، '.join(item.cities[:4]))}")
        if getattr(item, "levels", None):
            lines.append("🎓 مقاطع: " + html.escape('، '.join(_lv.get(l, l) for l in item.levels)))
        if getattr(item, "effect", None):
            lines.append("🗓️ تاریخ اثر: " + html.escape('، '.join(item.effect)))
        if getattr(item, "urgent", False):
            lines.append("⚡ فوریت: فوری")
        lines.append(f"✔️ اعتبار: {item.reliability}")
        registered = await pipeline.handle(text, source="عکس کاربر", force=False)
        lines.append("✅ به‌عنوان خبر ثبت و ارسال شد." if registered else "ℹ️ قبلاً ثبت شده بود.")
    else:
        lines.append("⚠️ به‌عنوان خبر تعطیلی/دایر تشخیص داده نشد.")
    await message.answer("\n".join(lines), parse_mode="HTML")


@router.message(Command("remind"))
async def cmd_remind(message: Message, command: CommandObject, db):
    """⏰ یادآوری شخصی — /remind 07:30 متن."""
    from datetime import datetime as _dt
    from zoneinfo import ZoneInfo as _ZI

    from .reminders import deserialize, parse_reminder, serialize

    uid = message.from_user.id
    args = (command.args or "").strip()
    key = f"reminds:{uid}"
    if not args:
        items = deserialize(await db.get_setting(key))
        if not items:
            await message.answer(
                "⏰ یادآوری فعالی نداری.\n\nمثال: <code>/remind 07:30 کیف مدرسه</code>\n"
                "فهرست: <code>/remind</code> | پاک کردن: <code>/remind پاک</code>")
            return
        lines = ["⏰ <b>یادآوری‌های تو:</b>"]
        for r in items:
            at = _dt.fromisoformat(r["at"])
            lines.append(f"• {to_fa_digits(at.strftime('%H:%M'))} — {html.escape(r['text'])}")
        lines.append("\nپاک کردن همه: <code>/remind پاک</code>")
        await message.answer("\n".join(lines))
        return
    if args in ("پاک", "clear", "حذف"):
        await db.set_setting(key, "[]")
        await message.answer("🗑️ همهٔ یادآوری‌ها پاک شد.")
        return
    r = parse_reminder(args)
    if not r:
        await message.answer("⚠️ قالب: <code>/remind 07:30 متن یادآوری</code>")
        return
    items = deserialize(await db.get_setting(key))
    items.append(r)
    await db.set_setting(key, serialize(items))
    at = _dt.fromisoformat(r["at"])
    today = _dt.now(_ZI("Asia/Tehran")).date()
    when = "امروز" if at.date() == today else "فردا"
    await message.answer(
        f"✅ یادآوری ثبت شد: ساعت <b>{to_fa_digits(at.strftime('%H:%M'))}</b> ({when})\n📌 {html.escape(r['text'])}")


@router.message(F.location)
async def msg_location(message: Message, db):
    from .geo import detect_province_by_location

    loc = message.location
    key = detect_province_by_location(loc.latitude, loc.longitude)
    if not key:
        await message.answer("⚠️ مکان شما شناسایی نشد. دوباره تلاش کن یا /myregion بزن.")
        return
    await db.set_user_provinces(message.from_user.id, key)
    await message.answer(
        f"📍 <b>استان شما شناسایی شد:</b> {html.escape(PROVINCE_NAMES[key])}\n\n"
        "✅ فیلتر اعلان‌ها روی همین استان تنظیم شد.\n"
        "برای تغییر: /myregion | شهر: /mycity",
        reply_markup=MAIN_KB)


@router.message(Command("search"))
async def cmd_search(message: Message, command: CommandObject, db):
    q = (command.args or "").strip()
    if not q:
        await message.answer("🔍 استفاده: <code>/search تعطیلی تهران</code>")
        return
    rows = await db.search_news(q, 8)
    if not rows:
        await message.answer(f"🔍 نتیجه‌ای برای «{html.escape(q)}» پیدا نشد.")
        return
    parts = [f"🔍 <b>نتایج جست‌وجو برای</b> «{html.escape(q)}»:\n"]
    for r in rows:
        emoji = "🔴" if r["kind"] == "closure" else "✅"
        title = html.escape((r["title"] or r["text"] or "")[:90])
        parts.append(f"{emoji} {title}… — {_fmt_row_time(r['ts'])}")
    await message.answer("\n".join(parts))


@router.message(Command("invite"))
async def cmd_invite(message: Message, db):
    uid = message.from_user.id
    count = int((await db.get_setting(f"invites:{uid}")) or "0")
    link = f"https://t.me/Akhbareetatil_bot?start=ref_{uid}"
    lines = [
        "🎁 <b>دعوت دوستان</b>",
        "",
        "لینک اختصاصی تو:",
        f"<code>{link}</code>",
        "",
        f"👥 دعوت‌شده‌های تو: <b>{to_fa_digits(str(count))}</b> نفر",
        "",
        "هرکس با این لینک عضو شود، به حساب تو ثبت می‌شود — بفرستش به گروه‌ها! 🚀",
    ]
    top = await db.settings_like("invites:", 5)
    top = [r for r in top if (r["value"] or "0").isdigit() and int(r["value"]) > 0]
    if top:
        lines += ["", "🏆 <b>دعوت‌کننده‌های برتر:</b>"]
        for i, r in enumerate(top, 1):
            lines.append(f"  {to_fa_digits(str(i))}. {to_fa_digits(r['value'])} دعوت")
    await message.answer("\n".join(lines))


# ===================== ادمین =====================

@admin_router.message(Command("post"))
async def cmd_post(message: Message, command: CommandObject, db, pipeline, admin_ids):
    if not _is_admin(message.from_user.id, admin_ids):
        return
    if not command.args:
        await message.answer("استفاده: <code>/post متن اطلاعیه</code>")
        return
    sent = await broadcast_raw(pipeline.bot, db, command.args)
    await message.answer(f"✅ اطلاعیه برای <b>{sent}</b> نفر ارسال شد.")


@admin_router.message(Command("inject"))
async def cmd_inject(message: Message, command: CommandObject, pipeline, admin_ids):
    if not _is_admin(message.from_user.id, admin_ids):
        return
    if not command.args:
        await message.answer("استفاده: <code>/inject متن خبر تعطیلی</code>")
        return
    item = await pipeline.handle(command.args, source="ورودی ادمین", force=True)
    if item is None:
        await message.answer("⚠️ این متن به‌عنوان خبر تعطیلی/دایر بودن تشخیص داده نشد.")
    else:
        await message.answer(
            f"✅ ارسال شد.\nنوع: {item.label}\nاستان: {html.escape(province_label(item.provinces))}")


@admin_router.message(Command("stats"))
async def cmd_stats(message: Message, db, admin_ids):
    if not _is_admin(message.from_user.id, admin_ids):
        return
    s = await db.stats()
    await message.answer(
        "📊 <b>آمار ربات</b>\n"
        f"👤 کاربران فعال: <b>{s['users']}</b>\n"
        f"📰 اخبار ثبت‌شده: <b>{s['news']}</b>\n"
        f"✉️ پیام‌های ارسال‌شده: <b>{s['sent']}</b>")


@admin_router.message(Command("channels"))
async def cmd_channels(message: Message, db, admin_ids):
    if not _is_admin(message.from_user.id, admin_ids):
        return
    from .config import load_channels

    file_channels = load_channels()
    db_channels = await db.list_channels()
    lines = ["📡 <b>کانال‌های زیر نظر (تلگرام):</b>"]
    for c in file_channels:
        lines.append(f"• @{html.escape(c)} (از config/channels.json)")
    for c in db_channels:
        lines.append(f"• @{html.escape(c)} (دیتابیس)")
    lines.append("\nبرای افزودن: <code>/addchannel username</code>")
    await message.answer("\n".join(lines))


@admin_router.message(Command("addchannel"))
async def cmd_addchannel(message: Message, command: CommandObject, db, admin_ids):
    if not _is_admin(message.from_user.id, admin_ids):
        return
    if not command.args:
        await message.answer("استفاده: <code>/addchannel username</code>")
        return
    username = command.args.strip().lstrip("@")
    await db.add_channel(username)
    await message.answer(
        f"✅ @{html.escape(username)} اضافه شد.\n"
        "برای اعمال، سرویس را ری‌استارت کنید: <code>sudo systemctl restart closure-bot</code>")


@admin_router.message(Command("removechannel"))
async def cmd_removechannel(message: Message, command: CommandObject, db, admin_ids):
    if not _is_admin(message.from_user.id, admin_ids):
        return
    if not command.args:
        await message.answer("استفاده: <code>/removechannel username</code>")
        return
    username = command.args.strip().lstrip("@")
    await db.remove_channel(username)
    await message.answer(
        f"✅ @{html.escape(username)} حذف شد.\n"
        "اگر در config/channels.json هم هست، آن را هم حذف و سرویس را ری‌استارت کنید.")


def setup_handlers(dp) -> None:
    dp.include_router(router)
    dp.include_router(admin_router)
