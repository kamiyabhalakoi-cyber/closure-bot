# -*- coding: utf-8 -*-
"""موتور نگارش (writer) — قوانین سخت‌گیرانهٔ تیتر، متن، دسته‌بندی و سیاست انتشار.

قواعد جدید:
  ۱) هیچ عنوان جایگزینی نیست؛ اعتبارسنج سخت (فارسی، ۱۵–۷۰ کاراکتر، جملهٔ کامل).
  ۲) تیتر: قلاب + وضوح + صداقت؛ ایموجی موضوعی اول؛ قفل واقعیت.
  ۳) متن: بازنویسی روزنامه‌نگارانه (قلاب، ۲-۳ نکته با ایموجی، جمع‌بندی/سؤال)، ≤۵۰۰.
  ۴) پست عمومی بدون «منبع»/لینک/دکمه؛ منبع فقط در دیتابیس و پیش‌نمایش REVIEW.
  ۵) برچسب «تأییدنشده» حذف شد؛ تک‌منبعیِ کم‌اعتبار اصلاً منتشر نمی‌شود.
  ۶) پایان: ۲-۳ هشتگ فارسی + امضای «⚡ تک‌نیوز | @teknews_farsi».
"""
from __future__ import annotations

import difflib
import html as _html
import re
from html.parser import HTMLParser

# ------------------------------------------------------------------ ثابت‌ها
MIN_LEN, MAX_LEN = 15, 70
LATIN_MAX = 0.30
POST_MAX_CHARS = 500
SIGNATURE = "⚡ تک‌نیوز | @teknews_farsi"

BANNED_TITLE_PHRASES = [
    "یک خبر مهم دیگر", "خبر تازه", "جزئیات مهم", "جزئیات بیشتر", "ادامه مطلب",
    "کلیک کنید", "حتما ببینید", "از دست نده", "شوکه شدیم", "این خبر منفجر شد",
    "آن‌طور که پیداست", "آنطور که پیداست", "کاراکتر خبر", "کاراکتر متن",
    "در این خبر", "در این مطلب",
]
HYPE_WORDS = ["شوکه‌کننده", "شوکه کننده", "باورنکردنی", "باور نکردنی",
              "حیرت‌انگیز", "هولناک", "بی‌نظیر", "منفجر شد"]
CLICHE_PATTERNS = [
    r"به نظر می[\s\u200c]?رسد(\s*که)?", r"به[\s\u200c]?نظر می[\s\u200c]?رسد(\s*که)?",
    r"در اینجا", r"به\s?[\u200c]?طور کامل", r"در واقع", r"شکستن پایین",
    r"شایان ذکر است", r"لازم به ذکر است", r"ذکر این نکته حائز اهمیت است",
    r"بیایید", r"نگاهی بیندازیم", r"در نتیجه می توان گفت",
]
_TOPIC_EMOJI = [
    (r"باتری|شارژ|battery|charg", "🔋"),
    (r"امنیت|باگ|هک|حریم|بدافزار|privacy|hack|vulnerab|ransomware|بدافزار", "🛡"),
    (r"بازی|گیم|فورتنیت|کنسول|پلی\u200c?استیشن|ایکس\u200c?باکس|نینتندو|استیم|گیمر|پابجی|کالاف|ماینکرفت", "🎮"),
    (r"هوش\s?مصنوعی|یادگیری ماشین|\bai\b|chatgpt|gemini|llm|gpt|copilot|مدل زبانی", "🤖"),
    (r"گوشی|موبایل|سامسونگ|آیفون|apple|samsung|android|ios|اندروید", "📱"),
    (r"چیپ|پردازنده|نیمه‌هادی|\btsmc\b|\bnvidia\b|\bamd\b|\bintel\b|\bqualcomm\b", "💻"),
    (r"فضا|ناسا|ماه|موشک|space|nasa|orbit|ماهواره", "🚀"),
    (r"بازی|گیم|ps5|xbox|nintendo|کنسول", "🎮"),
    (r"اینترنت|شبکه|وب|مرورگر|chrome|firefox|dns", "🌐"),
]
DEFAULT_EMOJI = "💡"
_HASHTAG_MAP = [
    (r"باتری|شارژ|battery|charg", ["#باتری", "#گوشی", "#فناوری"]),
    (r"امنیت|باگ|هک|حریم|بدافزار|privacy|hack|vulnerab", ["#امنیت_سایبری", "#حریم_خصوصی", "#فناوری"]),
    (r"هوش\s?مصنوعی|یادگیری ماشین|\bai\b|chatgpt|gemini|llm|gpt|مدل زبانی", ["#هوش_مصنوعی", "#فناوری"]),
    (r"گوشی|موبایل|سامسونگ|آیفون|apple|samsung|android|ios|اندروید", ["#گوشی", "#موبایل", "#فناوری"]),
    (r"چیپ|پردازنده|نیمه‌هادی|\btsmc\b|\bnvidia\b|\bamd\b|\bintel\b", ["#چیپ", "#سخت‌افزار", "#فناوری"]),
    (r"فضا|ناسا|ماه|موشک|space|nasa", ["#فضا", "#فناوری"]),
    (r"بازی|گیم|ps5|xbox|nintendo|کنسول", ["#گیم", "#فناوری"]),
    (r"اینترنت|شبکه|وب|مرورگر|chrome|firefox", ["#اینترنت", "#فناوری"]),
]
DEFAULT_HASHTAGS = ["#تکنولوژی", "#فناوری"]


# ------------------------------------------------------------------ ابزار
class _VisibleHTMLText(HTMLParser):
    """Extract visible text from feed/API HTML; discard attributes and active content."""

    _BLOCKS = {
        "address", "article", "blockquote", "div", "dl", "fieldset", "figcaption",
        "figure", "footer", "form", "h1", "h2", "h3", "h4", "h5", "h6",
        "header", "li", "main", "ol", "p", "section", "table", "tr", "ul",
    }
    _DROP_CONTENT = {"iframe", "object", "script", "style", "svg", "noscript"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._drop_stack: list[str] = []

    def _newline(self):
        if self.parts and not self.parts[-1].endswith("\n"):
            self.parts.append("\n")

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if self._drop_stack:
            if tag in self._DROP_CONTENT:
                self._drop_stack.append(tag)
            return
        if tag in self._DROP_CONTENT:
            self._drop_stack.append(tag)
            return
        if tag in {"br", "hr"}:
            self._newline()
        elif tag == "li":
            self._newline()
            self.parts.append("• ")
        elif tag in self._BLOCKS:
            self._newline()

    def handle_endtag(self, tag):
        tag = tag.lower()
        if self._drop_stack:
            if tag in self._drop_stack:
                index = len(self._drop_stack) - 1 - self._drop_stack[::-1].index(tag)
                del self._drop_stack[index:]
            return
        if tag in self._BLOCKS or tag in {"br", "hr"}:
            self._newline()

    def handle_data(self, data):
        if not self._drop_stack:
            self.parts.append(data)


def strip_html(text: str) -> str:
    """Remove markup/attributes, decode entities, and drop common syndicated-post footers."""
    raw = str(text or "")
    # Some feeds double-encode their HTML fragments (&amp;lt;p&amp;gt;...).
    for _ in range(2):
        decoded = _html.unescape(raw)
        if decoded == raw:
            break
        raw = decoded

    parser = _VisibleHTMLText()
    try:
        parser.feed(raw)
        parser.close()
        visible = "".join(parser.parts)
    except Exception:
        # HTMLParser is tolerant, but keep a safe text-only fallback for malformed feeds.
        visible = re.sub(r"<[^>]{1,1000}>", " ", raw)

    visible = visible.replace("\xa0", " ")
    visible = re.sub(r"[\r\t\f\v]+", " ", visible)
    visible = re.sub(r" *\n *", "\n", visible)
    visible = re.sub(r"[ ]{2,}", " ", visible)
    visible = re.sub(r"\n{3,}", "\n\n", visible)
    # Remove syndicated footer content such as "The post ... appeared first on ...".
    visible = re.sub(r"(?is)\bThe\s+post\b.*?\bappeared\s+first\s+on\b.*$", "", visible)
    visible = re.sub(r"(?im)^\s*(?:continue reading|read more|full story)\s*$", "", visible)
    return visible.strip()


def norm_digits(s: str) -> str:
    """ارقام فارسی/عربی → لاتین برای مقایسهٔ اعداد."""
    trans = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
    return s.translate(trans)


def strip_urls(text: str) -> str:
    """حذف هر URL از متن (پست عمومی نباید لینک داشته باشد) — بدون از دست رفتن خط‌شکنی."""
    text = re.sub(r"https?://\S+|www\.\S+", "", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    return "\n".join(line.strip() for line in text.splitlines()).strip()


def strip_cliches(text: str) -> str:
    """حذف کلیشه‌های ترجمهٔ ماشینی."""
    for pat in CLICHE_PATTERNS:
        text = re.sub(pat, "", text, flags=re.I)
    text = re.sub(r"\s{2,}", " ", text)
    return text.strip(" ،؛-\n")


def strip_foreign(text: str) -> str:
    """حذف الفباهای بیگانه (کریلی/کانا/چینی/یونانی/…) — فقط فارسی/عربی + لاتین بماند."""
    return re.sub(r"[\u0400-\u04FF\u0370-\u03FF\u0590-\u05FF\u3040-\u30FF"
                  r"\u3000-\u303F\u4E00-\u9FFF\uAC00-\uD7AF]", "", text)


def colloquialize(text: str) -> str:
    """گفتاریِ مؤدبانه: صرف‌های رسمی → محاوره‌ای + ارقام فارسی (مثل نمونه‌های کانال)."""
    pairs = [
        ("باتری تلیفون شما", "باتری گوشی‌ات"), ("باتری تلفن شما", "باتری گوشی‌ات"),
        ("تلیفون شما", "گوشی‌ات"), ("تلفن شما", "گوشی‌ات"), ("باتری شما", "باتری‌ات"),
        ("می کند", "می‌کنه"), ("می‌کند", "می‌کنه"), ("می کنند", "می‌کنن"),
        ("می‌کنند", "می‌کنن"), ("نگه می دارد", "نگه می‌داره"), ("نگه می‌دارد", "نگه می‌داره"),
        ("می دهد", "می‌ده"), ("می‌دهد", "می‌ده"), ("می شود", "می‌شه"),
        ("می‌شود", "می‌شه"), ("می تواند", "می‌تونه"), ("می‌تواند", "می‌تونه"),
        ("دارد", "داره"), ("دارند", "دارن"), ("می دانید", "می‌دونید"),
        ("اهمیت دارد", "اهمیت داره"), ("کمک می کند", "کمک می‌کنه"),
        ("خود را", "خودت رو"), ("گوشی شما", "گوشی‌ات"),
    ]
    for a, b in pairs:
        text = text.replace(a, b)
    text = text.translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))
    return text


def clip_clause(text: str, limit: int) -> str:
    """کوتاه‌سازی بدون بریدگی: فقط در مرز عبارت/فاصله، بدون کلمهٔ نیمه."""
    t = text.strip()
    if len(t) <= limit:
        return t
    cut = t[:limit]
    sp = max(cut.rfind(" "), cut.rfind("؛"), cut.rfind("،"))
    if sp < 8:
        sp = limit
    t = cut[:sp].strip(" ،؛:-—")
    t = re.sub(r"(^|\s)(و|از|به|در|با|که|را|رو|یا|تا|برای|این)\s*$", "", t).strip()
    return t


def topic_emoji(text: str) -> str:
    t = norm_digits(text).lower()
    for pat, emo in _TOPIC_EMOJI:
        if re.search(pat, t):
            return emo
    return DEFAULT_EMOJI


def hashtags_for(text: str) -> list:
    t = norm_digits(text).lower()
    for pat, tags in _HASHTAG_MAP:
        if re.search(pat, t):
            return tags
    return list(DEFAULT_HASHTAGS)


# ------------------------------------------------------------------ ۱) اعتبارسنج تیتر
def validate_title(title: str, source_title: str = "") -> tuple:
    """(معتبر؟، دلیل). فارسیِ کامل، ۱۵–۷۰ کاراکتر، جملهٔ کامل، بدون بریدگی/کلیشه/کپی."""
    t = (title or "").strip()
    if not t:
        return False, "empty"
    if len(t) < MIN_LEN:
        return False, "too-short"
    if len(t) > MAX_LEN:
        return False, "too-long"
    if re.search(r"https?://|www\.", t):
        return False, "url"
    persian = len(re.findall(r"[\u0600-\u06FF]", t))
    latin = len(re.findall(r"[A-Za-z]", t))
    if persian == 0:
        return False, "not-persian"
    if latin / max(1, persian + latin) > LATIN_MAX:
        return False, "latin-ratio"
    # الفبای بیگانه (کریلی/یونانی/چینی/…) ممنوع — فقط فارسی/عربی + لاتین برای برندها
    rest = re.sub(r"[\u0600-\u06FF A-Za-z0-9\u06F0-\u06F9\s\u200c.,،؛:؟!()\"'«»\-–…%+×/&#@*]", "", t)
    if any(ch.isalpha() for ch in rest):
        return False, "foreign-script"
    for w in _EN_STOPWORDS:
        if re.search(rf"\b{w}\b", t, re.I):
            return False, "latin-word"
    for w in re.findall(r"[A-Za-z][A-Za-z\-']*", t):
        if w.islower() and w.lower() not in _LATIN_LOWER_OK:
            return False, "latin-word"
    if "…" in t or re.search(r"\.\.\.\s*$", t):
        return False, "truncated"
    if re.search(r"[:؛\-—,]\s*$", t):
        return False, "truncated"
    if re.search(r"(^|\s)(و|از|به|در|با|که|را|رو|یا|تا|برای|این|می|یعنی|اما|ولی|چون|اگر|حتی|پس|بسیار|خیلی)\s*[؟!…]*\s*$", t):
        return False, "truncated"
    low = t.lower()
    for bad in BANNED_TITLE_PHRASES:
        if bad.lower() in low:
            return False, f"banned:{bad}"
    for bad in HYPE_WORDS:                      # شوکه‌کننده/باورنکردنی فقط اگر در منبع باشد
        if bad in t and bad not in (source_title or ""):
            return False, f"hype:{bad}"
    if source_title:
        ratio = difflib.SequenceMatcher(None, t.lower(), source_title.lower()).ratio()
        if ratio >= 0.85:
            return False, "raw-copy"
    if re.search(r"[*_`~]", t):
        return False, "markup"
    if "؟" not in t and not _VERB_RE.search(t):
        return False, "no-sentence"
    return True, "ok"


# ------------------------------------------------------------------ ۲) امتیازدهی: قلاب + وضوح + صداقت
_EN_STOPWORDS = frozenset("""
the there this that these those with from your you our have has had will would
could should about into than then they them their were was been being also just
when while what which who how why and but or not very words like some any
common problem problems fix error update new best guide review report study
device devices feature features user users system security future world market
price free launch release more most first last next every after before under over
western eastern northern southern global local major minor huge big small
""".split())

_LATIN_LOWER_OK = frozenset("""
pro max mini ultra se plus vs os api sdk usb nfc lte gpt llm ai vr ar mr 5g 4g
3d hd led ssd ram cpu gpu ip oled qled
""".split())

_VERB_RE = re.compile(
    r"می\u200c"                              # هر فعلِ حالِ با «می‌»
    r"|\b(است|هست|نیست|بود|بودند|شد|شود|شده|شدند|کرد|کند|کن|کنید|کردند|کرده|"
    r"دارد|ندارد|دارند|داره|نداره|دارن|ندارن|چیست|هستند|شوند|کنند|رسید|رسد|"
    r"گفت|گوید|گفته|ساخت|سازد|ساخته|داد|دهد|داده|آمد|آید|رفت|رود|یافت|دانست|"
    r"گرفت|گرفته|زد|زده|آورد|برد|ماند|گذشت|رساند|کشید|بشه|نشه|میشه|نمیشه|"
    r"ببین|ببینید|بخر|برو|بمان)\b")

_SUPERLATIVES = [
    ("اولین", r"\bfirst\b|\bdebut\b"), ("نخستین", r"\bfirst\b"),
    ("بزرگ‌ترین", r"\blargest\b|\bbiggest\b"), ("کوچک‌ترین", r"\bsmallest\b"),
    ("سریع‌ترین", r"\bfastest\b"), ("بهترین", r"\bbest\b"), ("بدترین", r"\bworst\b"),
    ("قدرتمندترین", r"\bmost powerful\b|\bpowerfullest\b"),
    ("ارزان‌ترین", r"\bcheapest\b"), ("گران‌ترین", r"\bmost expensive\b"),
    ("بی‌سابقه", r"\bunprecedented\b"), ("تاریخی", r"\bhistoric\b|\brecord\b"),
]
def _fact_lock(title: str, source_text: str) -> bool:
    """هر عدد/ادعای ابری (اولین، بزرگ‌ترین…) باید در متن منبع باشد (قفل واقعیت)."""
    nums = re.findall(r"[0-9\u06F0-\u06F9][0-9\u06F0-\u06F9\-–/٪%.,]*", title)
    src = norm_digits(source_text or "")
    if not all(norm_digits(n) in src for n in nums):
        return False
    src_l = source_text or ""
    for fa, en in _SUPERLATIVES:
        if fa in title and fa not in src_l and not re.search(en, src_l, re.I):
            return False
    return True


def score_title(title: str, source_text: str = "") -> float:
    """قلاب ۰٫۴ + وضوح ۰٫۳ + صداقت ۰٫۳ — برای انتخاب از بین کاندیدهای معتبر."""
    t = title.strip()
    s = 0.0
    # قلاب
    if re.match(r"[\U0001F300-\U0001FAFF⚡🔥🛡🔋🤖]", t):
        s += 0.15
    if re.search(r"[0-9\u06F0-\u06F9]", t):
        s += 0.10
    if t.endswith("؟") or "؛" in t:
        s += 0.10
    if 25 <= len(t) <= 58:
        s += 0.05
    # وضوح
    if not re.search(r"چیز|همه چیز|بعضی|احتمالاً|شاید", t):
        s += 0.15
    if len(re.findall(r"[\u0600-\u06FF]{3,}", t)) >= 3:
        s += 0.15
    # صداقت
    if not source_text or _fact_lock(t, source_text):
        s += 0.20
    else:
        s -= 0.30
    hype = [w for w in HYPE_WORDS if w in t]
    if hype and source_text and all(w in source_text for w in hype):
        s += 0.10
    elif not hype:
        s += 0.10
    return s


def pick_valid_title(candidates: list, source_title: str = "",
                     source_text: str = "") -> str | None:
    """بهترین کاندیدِ عبورکرده از اعتبارسنج + قفل واقعیت؛ اگر هیچ‌کدام → None."""
    ok = []
    for c in candidates:
        good, _ = validate_title(c, source_title)
        if good and (not source_text or _fact_lock(c, source_text)):
            ok.append(c)
    if not ok:
        return None
    return max(ok, key=lambda c: score_title(c, source_text))


# ------------------------------------------------------------------ ۵) دسته‌بندی مطلب
_GUIDE_RE = re.compile(
    r"\b(how[- ]?to|guide|tips?|ways to|tutorial|review|hands[- ]?on|step[- ]by[- ]step"
    r"|beginner|set(ting)? up|install|clean (your|up)|get better|what (is|are)|vs\.?|versus"
    r"|fix|troubleshoot|choosing|how (you|we) can)\b"
    r"|آموزش|راهنما|چگونه|مقایسه|بررسی|بهترین|نصب|تمیز کردن", re.I)
_OPINION_RE = re.compile(
    r"\b(opinion|editorial|commentary|the case (for|against)|we need to)\b"
    r"|نظر شخصی|یادداشت|چرا باید", re.I)


def classify_item(title: str, text: str = "") -> str:
    """news | guide | opinion — مطالب آموزشی/نظری به تأیید چندمنبعی نیاز ندارند."""
    t = f"{title} {text[:400]}"
    if _GUIDE_RE.search(t):
        return "guide"
    if _OPINION_RE.search(t):
        return "opinion"
    return "news"


# ------------------------------------------------------------------ ۵) سیاست انتشار (بدون برچسب)
def decide_publication(score: float, independent_sources: int, age_minutes: float,
                       credibility: int = 5, content_class: str = "news") -> tuple:
    """(منتشر شود؟، فوری؟) — برچسب «تأییدنشده» حذف شد.

    - guide/opinion: بدون نیاز به تأیید چندمنبعی؛ آستانهٔ ۵٫۵
    - news چندمنبعی: ۶٫۰ | news تک‌منبعیِ معتبر (≥۷): ۶٫۰
    - news تک‌منبعیِ کم‌اعتبار (<۷): هرگز منتشر نمی‌شود (نه با برچسب، نه بی‌برچسب)
    - خبر فوری: سن < ۴۵ دقیقه و امتیاز ≥ ۷٫۵
    """
    breaking = content_class == "news" and age_minutes < 45 and score >= 7.5
    if content_class in ("guide", "opinion"):
        return score >= 5.5, breaking
    if independent_sources < 2:
        if credibility < 7:
            return False, False
        return score >= 6.0, breaking
    return score >= 6.0, breaking
