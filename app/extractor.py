"""تشخیص اخبار تعطیلی/بازگشایی از متن، استخراج استان‌ها و هش یکتا."""
from __future__ import annotations

import hashlib
import logging
import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from .provinces import detect_provinces
from .provinces import detect_cities as _detect_cities, province_label

log = logging.getLogger(__name__)

# ---------- نرمال‌سازی متن ----------
_DIACRITICS = re.compile(r"[\u064B-\u065F\u0670\u0640]")
_PUNCT = re.compile(r"[^\w\s\u200c]", re.UNICODE)
_SPACES = re.compile(r"\s+")


def _fix_chars(t: str) -> str:
    t = t.replace("\u064a", "ی").replace("\u0643", "ک")  # ي/ك عربی -> فارسی
    t = _DIACRITICS.sub("", t)
    # ارقام عربی (٠-٩) و فارسی (۰-۹) -> لاتین برای هش یکسان
    for base in (0x0660, 0x06F0):
        for i in range(10):
            t = t.replace(chr(base + i), str(i))
    return t


def normalize_for_match(text: str) -> str:
    return _fix_chars(text)


def normalize_for_hash(text: str) -> str:
    t = _fix_chars(text)
    t = t.replace("\u200c", "")
    t = _PUNCT.sub(" ", t)
    t = _SPACES.sub(" ", t).strip().lower()
    return t


def text_hash(text: str) -> str:
    return hashlib.sha1(normalize_for_hash(text).encode("utf-8")).hexdigest()


# ---------- کلیدواژه‌ها ----------
# واژه‌های «تعطیلی / لغو / غیرحضوری»
CLOSURE_PHRASES = [
    "تعطیل", "تعطیلی", "تعطیل شد", "تعطیل شدند", "تعطیل اعلام شد",
    "غیرحضوری", "غیر حضوری", "مجازی برگزار", "آموزش مجازی", "کلاس مجازی",
    "لغو شد", "لغو امتحان", "لغو امتحانات", "لغو کلاس", "تعویق", "به تعویق افتاد",
    "تأخیر در شروع", "تاخیر در شروع", "دورکار", "دورکاری",
]

# عبارت‌های «دایر / باز / عادی» (خبر «تعطیل نیست» هم برای کاربر مفید است)
OPEN_PHRASES = [
    "تعطیل نیست", "تعطیل نخواهد بود", "تعطیل نشد", "دایر است", "دایر خواهد بود",
    "به روال عادی", "روال عادی", "حضوری دایر", "حضوری برگزار می‌شود", "بازگشایی مدارس",
]

# واژه‌های هدف (مدرسه/دانشگاه/اداره/بازار)
TARGET_PHRASES = [
    "مدرسه", "مدارس", "آموزش و پرورش", "آموزش‌وپرورش", "دانشگاه", "دانشگاه‌ها",
    "مهدکودک", "مهد کودک", "پیش‌دبستانی", "پیش دبستانی", "ابتدایی", "متوسطه",
    "امتحان", "امتحانات", "دانش‌آموز", "دانش آموز", "دانش‌آموزان", "دانشجو",
    "کلاس", "کلاس‌های درس", "مراکز آموزشی", "موسسات آموزشی", "موءسسات آموزشی",
    "اداره", "ادارات", "دستگاه‌های اجرایی", "دستگاه های اجرایی", "استانداری",
    "فرمانداری", "شورای تأمین", "ستاد مدیریت بحران", "بانک‌ها", "بازار",
    "سالن‌های ورزشی", "دانش‌آموزان",
]

# علل رایج (فقط امتیاز می‌دهند)
CAUSE_PHRASES = [
    "برف", "بارش", "یخبندان", "سرما", "برودت", "لغزندگی", "آلودگی هوا", "آلودگی",
    "ریزگرد", "گرد و غبار", "غبار", "سیل", "زلزله", "طوفان", "مه", "بارندگی",
    "آنفلوانزا", "آنفولانزا", "آنفلوآنزا", "ویروس", "بیماری", "قرنطینه", "گرما",
]


def _compile(phrases: list[str]) -> list[re.Pattern]:
    out = []
    for ph in phrases:
        words = ph.split()
        body = r"[\s\u200c]*".join(re.escape(w) for w in words)
        out.append(re.compile(r"(?<!\w)" + body + r"(?!\w)"))
    return out


_CLOSURE = _compile(CLOSURE_PHRASES)
_OPEN = _compile(OPEN_PHRASES)
_TARGET = _compile(TARGET_PHRASES)
_CAUSE = _compile(CAUSE_PHRASES)


@dataclass
class NewsItem:
    text: str
    source: str
    url: str = ""
    title: str = ""
    kind: str = "closure"          # closure | open
    provinces: list[str] = field(default_factory=list)
    cities: list[str] = field(default_factory=list)
    category: str = "other"        # madrasa | daneshgah | edari | other
    reliability: str = "unverified"  # confirmed | rumor | denied | unverified
    levels: list[str] = field(default_factory=list)   # pre|elem|middle|high
    effect: list[str] = field(default_factory=list)   # تاریخ/روز اثر خبر
    urgent: bool = False                              # ⚡ خبر فوری
    score: int = 0
    hash: str = ""

    @property
    def label(self) -> str:
        return "🔴 اعلام تعطیلی" if self.kind == "closure" else "✅ وضعیت دایر / بازگشایی"


def detect_category(text: str) -> str:
    """دستهٔ خبر: مدارس / دانشگاه‌ها / ادارات / سایر."""
    import re as _re

    if _re.search(r"مدارس|مدرسه|آموزش‌وپرورش|آموزش و پرورش|ابتدایی|متوسطه|پیش‌دبستانی|دبستان|دبیرستان", text):
        return "madrasa"
    if _re.search(r"دانشگاه|آموزش‌عالی|دانشکده|دانشجو|پردیس", text):
        return "daneshgah"
    if _re.search(r"ادارات|اداره|کارکنان دولت|دولتی|استانداری|فرمانداری|بانک", text):
        return "edari"
    return "other"


def detect_levels(text: str) -> list[str]:
    """مقاطع تحصیلی ذکرشده: pre|elem|middle|high."""
    import re as _re

    out: list[str] = []
    if _re.search(r"پیش‌دبستانی|پیش دبستانی|کودکستان|مهدکودک", text):
        out.append("pre")
    if _re.search(r"ابتدایی|دبستان", text):
        out.append("elem")
    if _re.search(r"متوسطهٔ اول|متوسطه اول|راهنمایی", text):
        out.append("middle")
    if _re.search(r"متوسطهٔ دوم|متوسطه دوم|دبیرستان|هنرستان", text):
        out.append("high")
    return out


_WEEKDAYS = ["شنبه", "یکشنبه", "دوشنبه", "سه‌شنبه", "سه شنبه", "چهارشنبه", "پنجشنبه", "جمعه"]
_MONTHS = ["فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور",
           "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند"]


def detect_effect(text: str) -> list[str]:
    """روز/تاریخ اثر خبر: فردا، شنبه، ۱۵ آذر، آخر هفته و…"""
    import re as _re

    found: list[str] = []

    def add(x: str) -> None:
        x = x.replace("سه شنبه", "سه‌شنبه")
        if x not in found:
            found.append(x)

    if "پس‌فردا" in text or "پس فردا" in text:
        add("پس‌فردا")
    if "فردا" in text:
        add("فردا")
    if "امروز" in text:
        add("امروز")
    if "آخر هفته" in text or "آخر هفته" in text:
        add("آخر هفته")
    for wd in _WEEKDAYS:
        if wd in text:
            add(wd)
    for m in _re.finditer(r"(۱[۰-۹]|[۱-۹]|۲[۰-۹]|۳[۰۱])\s*(" + "|".join(_MONTHS) + r")", text):
        add(f"{m.group(1)} {m.group(2)}")
    return found[:3]


def detect_urgent(text: str) -> bool:
    """⚡ خبر فوری: فوری/اضطراری/همین حالا + اعلان رسمی تعطیلی."""
    import re as _re

    if _re.search(r"فوری|اضطراری|همین حالا|فوراً|فورا |بی‌درنگ|آنی", text):
        return True
    return False


def classify_reliability(text: str) -> str:
    """اعتبار خبر: تأیید رسمی / شایعه / تکذیب‌شده / تأییدنشده."""
    import re as _re

    if _re.search(r"تکذیب|تکذیب شد|شایعه است|صحت ندارد|کذب", text):
        return "denied"
    if _re.search(r"شایعه|احتمال|احتمالاً|احتمالا|در حال بررسی|غیررسمی|رسانه‌های", text):
        return "rumor"
    if _re.search(r"تأیید|تایید|رسمی|استانداری|آموزش‌وپرورش اعلام|ستاد مدیریت بحران|طی اطلاعیه|به گزارش رسمی|مصوبه", text):
        return "confirmed"
    return "unverified"


def extract(text: str, source: str = "", url: str = "", title: str = "") -> NewsItem | None:
    """اگر متن، خبر تعطیلی/دایر بودن باشد NewsItem وگرنه None."""
    if not text or len(text.strip()) < 15:
        return None

    mtext = normalize_for_match(text)
    closure_hits = sum(1 for p in _CLOSURE if p.search(mtext))
    open_hits = sum(1 for p in _OPEN if p.search(mtext))
    target_hits = sum(1 for p in _TARGET if p.search(mtext))
    cause_hits = sum(1 for p in _CAUSE if p.search(mtext))
    provinces = detect_provinces(mtext)

    # قاعده: باید هم نشانهٔ تعطیلی/دایر باشد هم موضوع آموزشی/اداری
    if target_hits == 0:
        return None

    if closure_hits == 0 and open_hits == 0:
        return None

    kind = "closure"
    if closure_hits == 0 and open_hits > 0:
        kind = "open"
    # «تعطیل نیست» حاوی «تعطیل» است؛ اگر عبارت باز هم هست، نوع باز می‌شود
    if open_hits > 0 and closure_hits <= open_hits:
        kind = "open"

    score = closure_hits * 3 + open_hits * 3 + target_hits * 2 + cause_hits + len(provinces) * 2

    return NewsItem(
        text=text.strip(),
        source=source,
        url=url,
        title=title.strip(),
        kind=kind,
        provinces=provinces,
        cities=[c for c, _p in _detect_cities(mtext)],
        category=detect_category(mtext),
        reliability=classify_reliability(mtext),
        levels=detect_levels(mtext),
        effect=detect_effect(mtext),
        urgent=detect_urgent(mtext),
        score=score + (4 if detect_urgent(mtext) else 0),
        hash=text_hash(f"{title}\n{text}"),
    )


class Deduper:
    """جلوگیری از ارسال تکراری: هش دقیق + شباهت متنی."""

    def __init__(self, window: int = 300, ratio: float = 0.82):
        self._seen_hashes: set[str] = set()
        self._recent_norms: list[str] = []
        self._window = window
        self._ratio = ratio

    def remember(self, item: NewsItem) -> None:
        self._seen_hashes.add(item.hash)
        norm = normalize_for_hash(item.text)[:400]
        self._recent_norms.append(norm)
        if len(self._recent_norms) > self._window:
            self._recent_norms.pop(0)

    def is_duplicate(self, item: NewsItem) -> bool:
        if item.hash in self._seen_hashes:
            return True
        norm = normalize_for_hash(item.text)[:400]
        for old in self._recent_norms[-120:]:
            if abs(len(old) - len(norm)) > 160:
                continue
            if SequenceMatcher(None, norm, old).ratio() >= self._ratio:
                return True
        return False
