"""⑧/۷ موتور رفتار انسانی و مدیریت گروه — ریتم تصادفی، ساعات فعال/سکوت،
قالب متنوع، پاسخ به اعضا، خوش‌آمد، مبارزه با اسپم (warn←mute←ban)،
صداقت دربارهٔ ربات بودن.
"""
from __future__ import annotations

import datetime
import random

from .pure import (TemplateMixer, honest_bot_answer, in_quiet_hours,
                   moderation_action, next_gap_minutes, spam_score)

TEHRAN = datetime.timezone(datetime.timedelta(hours=3, minutes=30))


def load_rhythm_config(path: str = "config/style_guide.yaml") -> dict:
    """خواندن تنظیمات ریتم انتشار از style_guide.yaml."""
    from pathlib import Path
    import yaml
    try:
        d = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
        return d.get("rhythm") or {}
    except Exception:
        return {}


class HumanRhythm:
    """فاصلهٔ انتشار تصادفی + ساعات سکوت شبانه + مسیر سریع خبر فوری."""

    def __init__(self, cfg: dict = None, rng: random.Random = None):
        cfg = cfg if cfg is not None else load_rhythm_config()
        self.lo = cfg.get("publish_gap_min", 14)
        self.hi = cfg.get("publish_gap_max", 42)
        self.mode = cfg.get("publish_gap_mode", 22)
        self.breaking_lo = cfg.get("breaking_gap_min", 3)
        self.breaking_hi = cfg.get("breaking_gap_max", 7)
        q = cfg.get("quiet_hours", {})
        self.quiet_start = q.get("start", 90)
        self.quiet_end = q.get("end", 420)
        self.rng = rng or random.Random()

    def is_quiet_now(self, now: datetime.datetime = None) -> bool:
        now = now or datetime.datetime.now(TEHRAN)
        return in_quiet_hours(now.hour * 60 + now.minute, self.quiet_start, self.quiet_end)

    async def wait_turn(self, now: datetime.datetime = None, breaking: bool = False):
        """هر وقت نوبت انتشار است: خبر فوری ۳–۷ دقیقه؛ خبر عادی تا پایان سکوت + ۱۴–۴۲ دقیقه (میانگین ۲۲)."""
        import asyncio
        if breaking:
            gap = self.rng.uniform(self.breaking_lo, self.breaking_hi)
            await asyncio.sleep(gap * 60)
            return
        now = now or datetime.datetime.now(TEHRAN)
        if self.is_quiet_now(now):
            mins_to_morning = (self.quiet_end - (now.hour * 60 + now.minute)) % 1440
            await asyncio.sleep(mins_to_morning * 60)
        await asyncio.sleep(next_gap_minutes(self.rng, self.lo, self.hi, self.mode) * 60)


class TemplateEngine:
    """قالب‌های متنوع پست — شروع/جمع‌بندی/نظرِ گاه‌به‌گاه، بدون تکرار."""

    def __init__(self, rng: random.Random = None):
        self.mixer = TemplateMixer()
        self.rng = rng or random.Random()

    def decorate(self, job: dict) -> dict:
        opener = self.mixer.pick(self.mixer.openers, self.rng)
        closer = self.mixer.pick(self.mixer.closers, self.rng)
        job["opinion"] = ""
        if self.rng.random() < 0.25:                 # گاهی یک نظر کوتاه
            job["opinion"] = self.mixer.pick(self.mixer.opinions, self.rng)
        job["opener"] = opener
        job["closer"] = closer
        return job


class GroupManager:
    """مدیریت گروه: خوش‌آمد، اسپم، پلکان مجازات، پاسخ به اعضا."""

    def __init__(self, cfg: dict = None, llm=None, ban_callback=None):
        mod = (cfg or {}).get("moderation", {})
        self.welcome = mod.get("welcome_message", "سلام! 👋 خوش اومدی.")
        self.max_links = mod.get("max_links", 2)
        self.llm = llm
        self.ban_callback = ban_callback          # async (chat, user, action)
        self._records: dict = {}                  # user_id -> {"warns":..,"mutes":..}

    async def on_message(self, message) -> str | None:
        """خروجی: پیام پاسخ ربات یا None. اسپم → اقدام مoderation."""
        text = message.text or ""
        user = message.from_user.id if message.from_user else 0

        honest = honest_bot_answer(text)           # «رباتی؟» → صداقت
        if honest:
            return honest

        if spam_score(text, self.max_links) >= 1.5:
            rec = self._records.setdefault(user, {"warns": 0, "mutes": 0})
            action = moderation_action(rec["warns"], rec["mutes"])
            if action == "warn":
                rec["warns"] += 1
                return "⚠️ لطفاً اسپم و تبلیغ نفرستید."
            if action.startswith("mute"):
                rec["mutes"] += 1
                if self.ban_callback:
                    await self.ban_callback(message.chat.id, user, action)
                return "⛔ به‌دلیل اسپم، چت شما موقتاً محدود شد."
            if self.ban_callback:
                await self.ban_callback(message.chat.id, user, "ban")
            return "🚫 کاربر به‌دلیل تکرار اسپم مسدود شد."

        # پاسخ به سؤال اعضا دربارهٔ خبرها — کوتاه و دوستانه
        if message.reply_to_message and len(text) > 8:
            ctx = (message.reply_to_message.text or "")[:600]
            if self.llm is not None and getattr(self.llm, "enabled", False):
                out = await self.llm.complete(
                    "دستیار کانال تکنولوژی هستی. کوتاه و دوستانه جواب بده. "
                    "اگر مطمئن نیستی صادقانه بگو.", f"خبر: {ctx}\nسؤال: {text}",
                    strength="small")
                return out or None
            return "سؤال خوبیه! 🙌 اگه اطلاعات بیشتری داشتم حتماً می‌گم."
        return None

    def welcome_text(self) -> str:
        return self.welcome
