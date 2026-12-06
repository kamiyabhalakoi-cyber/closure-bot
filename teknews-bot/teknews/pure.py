"""هستهٔ خالص سیستم — فقط stdlib. الگوریتم‌های موتورها این‌جا هستند تا بدون
هیچ وابستگی خارجی قابل‌تست و قابل‌استفاده باشند. وابستگی‌های زیرساختی (Redis،
Postgres، LLM) در engineها «تزریق» می‌شوند (dependency injection).
"""
from __future__ import annotations

import hashlib
import math
import random
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Callable, Optional
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

# ------------------------------------------------------------------ مدل‌ها


@dataclass
class NewsItem:
    """یک خبر خام از هر منبع."""
    title: str
    url: str
    text: str = ""
    source_name: str = ""
    source_type: str = "rss"
    lang: str = "en"
    credibility: int = 5
    topic: str = "tech"
    published_at: float = 0.0
    image_url: str = ""
    author: str = ""

    @property
    def uid(self) -> str:
        return hashlib.sha1(normalize_url(self.url).encode()).hexdigest()[:16]


@dataclass
class Cluster:
    """خوشهٔ یک رویداد — چند خبر مستقل از یک اتفاق."""
    cluster_id: str
    lead: NewsItem
    members: list = field(default_factory=list)   # [(source_name, url)]
    embedding: list = field(default_factory=list)

    @property
    def independent_sources(self) -> int:
        return len({m[0] for m in self.members}) or 1


@dataclass
class PostJob:
    """کارِ آمادهٔ انتشار پس از تایتل‌زنی و ترجمه."""
    cluster_id: str
    title: str
    summary: str
    source_name: str
    source_url: str
    image_url: str = ""
    score: float = 0.0
    breaking: bool = False
    unverified: bool = False
    opinion: str = ""

# ------------------------------------------------------------------ URL


_TRACKING_PARAMS = re.compile(
    r"^(utm_.*|fbclid|gclid|ref|ref_src|mc_cid|mc_eid|igshid|_ga|spm)$", re.I)


def normalize_url(url: str) -> str:
    """نرمال‌سازی URL: حذف پارامترهای ردیابی، fragment و اسلش انتهایی."""
    try:
        p = urlparse(url.strip())
    except Exception:
        return url.strip().lower()
    host = (p.hostname or "").lower().removeprefix("www.")
    query = [(k, v) for k, v in parse_qsl(p.query) if not _TRACKING_PARAMS.match(k)]
    path = p.path.rstrip("/") or "/"
    return urlunparse(("", host, path, "", urlencode(sorted(query)), ""))

# ------------------------------------------------------------------ شباهت


def hash_embed(text: str, dim: int = 256) -> list:
    """embedding لغویِ قطعی (fallback بدون مدل): bigram hashing با امضای ±۱."""
    vec = [0.0] * dim
    tokens = re.findall(r"[\w\u0600-\u06FF]+", text.lower())
    for i in range(len(tokens) - 1):
        bg = tokens[i] + " " + tokens[i + 1]
        h = int(hashlib.md5(bg.encode()).hexdigest(), 16)
        vec[h % dim] += 1.0 if (h >> 8) & 1 else -1.0
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def cosine(a: list, b: list) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    return sum(x * y for x, y in zip(a, b))


# --- قاعدهٔ ترکیبی هم‌داستانی (کالیبره‌شده روی ۳۰+ جفت واقعی، ۲۰۲۶-۱۲) ---
# cos تنها کافی نیست؛ «هم‌کد» هم سیگنال ادغام نیست:
#   جفت‌های هم‌کدِ غیرمرتبط (S26 دوربین vs باتری) تا 0.592 می‌آیند!
#   پس برای هم‌کدها آستانهٔ سخت (0.62)؛ بها: پارافراز بسیار شدید (0.387) جا می‌افتد —
#   ادغام نادرست (گم شدن خبر) بدتر از دو پست از یک خبر است.
_CODE_MIN = 0.62       # آستانهٔ سخت وقتی «کد مشترک» (m5، gpt-6، s26) هست
_SCORE_MISMATCH = 0.85 # فقط یکی امتیاز (۲-۱) دارد → غیرمرتبط مگر تقریباً یکسان
_SCORE_CONFLICT = 0.90 # هر دو امتیاز دارند ولی متفاوت (۲-۱ در برابر ۳-۰)

_ARABIC_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
_CODE_RE = re.compile(r"(?:[a-z]{1,8}-?\d{1,6}[a-z]{0,4}|\d{1,6}[a-z]{1,8})")
_SCORE_RE = re.compile(r"(\d{1,3})\s*(?:[-–—]|بر)\s*(\d{1,3})")


def _title_features(title: str):
    """(کدها، امتیازهای بازی) از تیتر — برای قاعدهٔ ترکیبی."""
    t = (title or "").lower().translate(_ARABIC_DIGITS)
    codes = set(_CODE_RE.findall(t))
    scores = {tuple(sorted(m)) for m in _SCORE_RE.findall(t)}
    return codes, scores


def is_near_dup(a: list, b: list, threshold: float = 0.86,
                title_a: str = "", title_b: str = "") -> bool:
    """هم‌داستان؟ cos خالی کافی نیست — با تیترها قاعدهٔ ترکیبی اعمال می‌شود.

    بدون تیتر (سازگاری عقب‌رو): فقط cos ≥ threshold.
    """
    c = cosine(a, b)
    if not title_a or not title_b:
        return c >= threshold
    ca, sa = _title_features(title_a)
    cb, sb = _title_features(title_b)
    if sa != sb:
        # نمایهٔ امتیاز ناهماهنگ: یکی «۲-۱» دارد آن‌یکی نه، یا امتیازها متفاوت‌اند
        return c >= (_SCORE_CONFLICT if (sa and sb) else _SCORE_MISMATCH)
    if ca & cb:
        # کد مشترک (m5 / gpt-6 / s26): همان محصول ولی لزوماً همان رویداد — سخت‌گیرانه
        return c >= _CODE_MIN
    return c >= threshold

# ------------------------------------------------------------------ قفل واقعیت


_NUM = re.compile(r"[\d٠-٩]+(?:[.,٫][\d٠-٩]+)?\s?(?:%|٪)?")
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫", "01234567890123456789.")
_NAME = re.compile(r"\b[A-Z][a-zA-Z]+(?:\s[A-Z][a-zA-Z]+){0,3}\b")
_NON_ENTITY_EN = {
    "the", "a", "an", "common", "how", "why", "what", "when", "where", "who",
    "which", "here", "there", "this", "that", "these", "those", "new", "best",
    "top", "first", "last", "next", "more", "most", "some", "many", "every",
    "all", "both", "each", "other", "another", "such", "only", "own", "same",
    "just", "now", "after", "before", "inside", "under", "over", "with", "from",
    "into", "during", "until", "against", "among", "despite", "towards", "upon",
    "about", "above", "across", "around", "behind", "below", "between", "beyond",
    "can", "will", "should", "could", "would", "may", "might", "must", "watch",
    "read", "report", "study", "update", "review", "guide", "fix", "error",
    "problem", "problems", "device", "devices", "feature", "features", "users",
}


def extract_facts(text: str) -> list:
    """ادعاهای قابل‌بررسی: اعداد + نام‌های خاص (برای قفل واقعیت)."""
    nums = [m.group(0).strip().lower() for m in _NUM.finditer(text)]
    names = [m.group(0).strip() for m in _NAME.finditer(text)
             if m.group(0).lower() not in _NON_ENTITY_EN]
    return nums + names


def fact_lock(title: str, source_text: str) -> bool:
    """هر عدد/نامِ درون تایتل باید در متن منبع وجود داشته باشد."""
    src = unicodedata.normalize("NFKC", source_text).lower().translate(_DIGITS)
    for fact in extract_facts(title):
        f = unicodedata.normalize("NFKC", fact).lower().translate(_DIGITS).rstrip(".")
        if f and f not in src:
            return False
    return True

# ------------------------------------------------------------------ تایتل


@dataclass
class StyleGuide:
    tone: str = "دوستانه و خبری"
    max_len: int = 80
    min_len: int = 30
    use_emoji: bool = True
    no_clickbait: bool = True
    forbidden: list = field(default_factory=lambda: [
        "کلیک کنید", "شوکه شدیم", "باورنکردنی", "حتما ببینید", "از دست نده"])


def score_title(cand: str, style: StyleGuide, source_has_numbers: bool) -> float:
    """امتیاز کاندید تایتل: طول، سبک، ممنوعیت‌ها، ایموجی، اطلاع‌رسانی."""
    s = 0.0
    n = len(cand)
    if n > style.max_len or n < style.min_len:
        return -10.0
    s += 3.0 - abs(n - 65) / 25.0            # شیرینی طول ~۶۵
    for bad in style.forbidden:
        if bad in cand:
            s -= 5.0
    if style.no_clickbait and re.search(r"[!！]{2,}|\?\?", cand):
        s -= 2.0
    if source_has_numbers and re.search(r"\d", cand):
        s += 1.5
    if style.use_emoji and re.search(r"[\U0001F300-\U0001FAFF⚡]", cand):
        s += 0.5
    if re.search(r"(می‌شود|شد|می‌کند|کرد|ارائه|رونمایی|افزایش|کاهش|آغاز)", cand):
        s += 0.8   # تایتلِ خبری، نه احساسیِ صِرف
    return s


def pick_title(candidates: list, style: StyleGuide, source_text: str) -> Optional[str]:
    """بهترین کاندیدِ عبورکرده از قفل واقعیت."""
    ok = [c for c in candidates if fact_lock(c, source_text)]
    if not ok:
        return None
    has_nums = bool(re.search(r"\d", source_text))
    return max(ok, key=lambda c: score_title(c, style, has_nums))

# ------------------------------------------------------------------ اهمیت‌دهی


def importance_score(credibility: int, independent_sources: int, age_minutes: float,
                     topic_fit: float = 0.7, engagement: float = 0.5) -> float:
    """امتیاز اهمیت = اعتبار + منابع مستقل + تازگی + تناسب موضوع + تعامل."""
    freshness = max(0.0, 1.0 - age_minutes / (24 * 60))
    return (0.30 * credibility
            + 0.20 * min(independent_sources, 5) / 5 * 10
            + 0.20 * freshness * 10
            + 0.15 * topic_fit * 10
            + 0.15 * engagement * 10)


def decide_publication(score: float, independent_sources: int, age_minutes: float,
                       credibility: int = 5):
    """(منتشر شود؟، فوری؟، برچسب تأییدنشده؟) طبق قوانین موتور ۳.
    تک‌منبعی از منبع معتبر (≥۷): با برچسب «تأییدنشده» اگر امتیاز ≥۶.
    تک‌منبعی از منبع ضعیف: فقط اگر امتیاز ≥۷.۵."""
    breaking = age_minutes < 45 and score >= 7.5
    if independent_sources < 2:
        if credibility >= 7:
            return score >= 6.0, breaking, True
        return score >= 7.5, breaking, True
    return score >= 6.0, breaking, False

# ------------------------------------------------------------------ ریتم انسانی


def next_gap_minutes(rng: random.Random, lo: int = 18, hi: int = 95, mode: int = 32) -> float:
    """فاصلهٔ انتشار مثل رفتار آدم: بیشتر نزدیک mode، گاهی بلند."""
    return rng.triangular(lo, hi, mode)


def in_quiet_hours(hour_minute: int, start: int = 90, end: int = 450) -> bool:
    """سکوت شبانه: پیش‌فرض ۰۱:۳۰ تا ۰۷:۳۰ (بر حسب دقیقهٔ روز)."""
    return start <= hour_minute < end


@dataclass
class TemplateMixer:
    """قالب متنوع پست — بدون تکرار پشت‌سرهم."""
    openers: list = field(default_factory=lambda: [
        "خبر تازه ⚡", "این یکی مهمه 👀", "بدون مقدمه، این 👇", "تازه رسید 🔴",
        "یه خبر خوب ☕", "داستان از اینجا شروع شد:", "بذارید اول بگم ماجرا از چه قراره:"])
    closers: list = field(default_factory=lambda: [
        "باید دید در عمل چطور از آب درمیاد.", "نظر شما چیه؟",
        "ما که حسابی کنجکاو شدیم.", "جزئیات بیشتر رو دنبال کنید.",
        "ببینیم رقبا چی جواب می‌دن."])
    opinions: list = field(default_factory=lambda: [
        "به نظرم این حرکت بازارو حسابی تکون میده.",
        "اگه عملی بشه، بازی عوض میشه."])
    _recent: list = field(default_factory=list)

    def pick(self, pool: list, rng: random.Random) -> str:
        choices = [x for x in pool if x not in self._recent[-4:]] or pool
        out = rng.choice(choices)
        self._recent.append(out)
        return out

# ------------------------------------------------------------------ مدیریت گروه

_BANNED = re.compile(
    r"(کانال\s*ما|ارز\s*دیجیتال\s*رایگان|سود\s*تضمینی|forex|crypto\s*giveaway"
    r"|🎰|💰\s*رایگان|bit\.ly/\w+\s+bit\.ly/\w+)", re.I)


def spam_score(text: str, max_links: int = 2) -> float:
    """امتیاز اسپم: لینک انبوه، کلمات ممنوعه، فریاد حروف بزرگ."""
    s = 0.0
    links = len(re.findall(r"https?://|t\.me/", text))
    if links > max_links:
        s += 1.0 + 0.5 * (links - max_links)
    if _BANNED.search(text):
        s += 2.0
    letters = [c for c in text if c.isalpha()]
    if letters and sum(c.isupper() for c in letters) / len(letters) > 0.6 and len(letters) > 12:
        s += 0.8
    return s


def moderation_action(warnings: int, mutes: int) -> str:
    """پلکان: اخطار ← mute بلندتر ← بن."""
    if warnings == 0:
        return "warn"
    if mutes == 0:
        return "mute_6h"
    if mutes == 1:
        return "mute_24h"
    return "ban"


def honest_bot_answer(text: str) -> Optional[str]:
    """اگر صادقانه پرسید «رباتی؟» — انکار نکن."""
    if re.search(r"(رباتی|ربات هستی|تو انسانی|آیا\s*بات|are you a bot|bot\?)",
                 text, re.I):
        return ("آره، رباتم 🤖 — ولی خبرها رو با دقت انتخاب و می‌نویسم. "
                "سوالی داشتی بپرس، اگه بلدم جواب می‌دم.")
    return None

# ------------------------------------------------------------------ خلاصه‌ساز


def trim_summary(text: str, max_sentences: int = 4, max_chars: int = 420) -> str:
    """خلاصهٔ ۲ تا ۴ خطی — نه بازنشر کامل."""
    sents = [s.strip() for s in re.split(r"(?<=[.!؟])\s+", text) if s.strip()]
    out = sents[:max_sentences]
    summary = " ".join(out)
    if len(summary) > max_chars:
        summary = summary[:max_chars].rsplit(" ", 1)[0] + "…"
    return summary
