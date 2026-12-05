# -*- coding: utf-8 -*-
"""🚀 موتور اختصاصی اخبار تک — @teknews_farsi

خبر می‌خواند → صفحهٔ مقاله را باز می‌کند → «کیست/چیست» را توضیح می‌دهد →
«چی شده» را می‌گوید → با ترجمهٔ گوگل، عکس واقعیِ خودِ خبر و تیتر انسانیِ
غیرتکراری پست می‌کند. بدون نام منبع — سبک گزارش اختصاصیِ کانال.
"""
import hashlib
import html
import json
import os
import random
import re
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "data" / "tech_state.json"

if not os.environ.get("TECH_NEWS_BOT_TOKEN"):
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.strip().startswith("#"):
            k, _, v = line.partition("=")
            os.environ.setdefault(k.strip(), v.strip())

TOKEN = os.environ.get("TECH_NEWS_BOT_TOKEN", "").strip()
CHANNEL = os.environ.get("TECH_NEWS_CHANNEL", "@teknews_farsi").strip()
MIN_GAP_SEC = 30 * 60

SOURCES = [
    ("The Verge", 5, "https://www.theverge.com/rss/index.xml"),
    ("Ars Technica", 5, "https://feeds.arstechnica.com/arstechnica/index"),
    ("TechCrunch", 4, "https://techcrunch.com/feed/"),
    ("Wired", 4, "https://www.wired.com/feed/rss"),
    ("MIT Technology Review", 5, "https://www.technologyreview.com/feed/"),
    ("Engadget", 3, "https://www.engadget.com/rss.xml"),
    ("9to5Google", 3, "https://9to5google.com/feed/"),
    ("MacRumors", 3, "https://feeds.macrumors.com/macrumors"),
    ("Reddit Technology", 4, "https://www.reddit.com/r/technology/.rss"),
    ("Reddit Gadgets", 4, "https://www.reddit.com/r/gadgets/.rss"),
    ("Reddit Artificial", 4, "https://www.reddit.com/r/artificial/.rss"),
    ("Reddit Futurology", 3, "https://www.reddit.com/r/Futurology/.rss"),
    ("Hacker News", 4, "https://news.ycombinator.com/rss"),
    ("Product Hunt", 3, "https://www.producthunt.com/feed"),
    ("MKBHD", 3, "https://www.youtube.com/feeds/videos.xml?channel_id=UCBJycsmduvYEL83R_U4JriQ"),
    ("Linus Tech Tips", 3, "https://www.youtube.com/feeds/videos.xml?channel_id=UCXuqSBlHAE6Xw-yeJA0Tunw"),
    ("Zoomit", 4, "https://www.zoomit.com/rss/"),
    ("Digiato", 4, "https://digiato.com/rss"),
    ("آی‌تی‌ایران", 3, "https://itiran.com/rss"),
    ("فارنت", 3, "https://farnet.ir/feed/"),
    ("ترنجی", 3, "https://toranji.ir/feed/"),
    ("مجله دیجی‌کالا", 3, "https://www.digikala.com/mag/feed/"),
]

WOW = ["ai", "gpt", "quantum", "breakthrough", "revolution", "first", "leak", "official",
       "launch", "record", "billion", "humanoid", "robot", "spacex", "nasa", "chip",
       "apple", "google", "openai", "tesla", "بهترین", "مهم", "بزرگ"]

HOOKS = [
    "دارم بهتون میگم این یکی واقعاً خاصه 👀",
    "خودم که خوندم شوکه شدم 😳",
    "بچه‌ها اینو حتماً ببینید…",
    "یه خبر داغ دارم براتون، بشینید ☕",
    "امروز یه چیزی دیدم که مجبور شدم بذارمش اینجا",
    "جدی میگم، این خبر باحاله 🔥",
    "اینو باید میذاشتم، نمی‌شد نذارمش 👇",
    "بازم تکنولوژی غافلگیرم کرد 🤯",
    "خبر مهمِ امروز همینه، بقیه‌اش حاشیه‌ست ⚡",
    "یکی از اون خبرای «وای خدای من» هست 😱",
    "بالاخره رونمایی شد، اونم چه رونمایی‌ای 🚀",
    "داریم می‌بینیمش جلوی چشممون داره اتفاق میفته 👁️",
    "دیگه وقتش بود! بالاخره شد 💥",
    "امشب بحث اصلیتون این باشه 💬",
    "این خبر رو صبح که دیدم کپ‌کردم 😮",
    "باید اعتراف کنم این یکی منو هیجان‌زده کرد ✨",
    "بهترین خبری که این چند روز شنیدم 🏆",
    "یه قدم بزرگ دیگه برداشته شد 🗺️",
    "اینا دارن کاری می‌کنن که فیلم‌ها نشون می‌دادن 🎬",
    "خودم مشتاقم بیشتر بدونم، شما چطور؟ 🤔",
    "خبر تازه از راه رسید، تازه و داغ 🔴",
    "همین الان خوندمش، گفتم شما هم ببینید 📲",
    "دنیای تک امروز نفس‌گیر شده 😮‍💨",
    "این یکی رو واقعاً دوست داشتم ❤️",
    "کاش می‌تونستم بیشتر توضیح بدم ولی خودت ببین 👀",
    "بازار داغ داغه 🔥",
    "یه اتفاق خوب دیگه افتاد 🎉",
    "فکر کنم تا چند وقت بحثش باشه 🗣️",
    "این خبر رو از دست ندید، ضرر می‌کنید 🙌",
    "نگاه کنید چه خبر شده 😍",
    "کم‌کم داره جدی می‌شه همه‌چی ⚙️",
    "خبر خوبِ امروز برای شما 🌅",
    "دیگه رسماً آینده شروع شده 🔮",
    "یکی باید اینو می‌ذاشت، پس من گذاشتم 😌",
    "بدون مقدمه، این 👇",
]

LEADS = [
    "بذارید اول بگم ماجرا از چه قراره:",
    "قبل از خودِ خبر، یه توضیح کوتاه:",
    "اول بگم این وسط چه خبره، بعد بریم سراغ اصل ماجرا:",
    "بذارید قصه رو از اول بگم:",
    "یه مقدمهٔ کوتاه لازمه:",
    "اول یه سری توضیح، بعد خبرِ اصلی:",
    "بگذارید اول آب‌خوش از گلویتان پایین برود، بعد خبر 👇",
    "داستان از اینجا شروع می‌شه:",
]

TRANSITIONS = [
    "خب، خودِ خبر:",
    "و اما اصل ماجرا:",
    "چی شده؟ این:",
    "اتفاقی که افتاده:",
    "خبرِ اصلی اینه:",
    "حالا برسیم به چیزی که افتاده:",
    "و اما چی شد:",
    "ماجرا همین‌جا جدی می‌شه:",
]

OPINION = [
    "به نظرم این حرکت بازارو حسابی تکون میده.",
    "فعلاً که همه‌جا خبرساز شده.",
    "باید دید در عمل چطور از آب درمیاد.",
    "خودم که مشتاقم بیشتر درباره‌اش بدونم.",
    "نظر شما چیه؟ زیر پست بگید.",
    "ببینیم رقبا چی جواب می‌دن.",
    "اینا واقعاً دارن سریع جلو می‌رن.",
    "امیدوارم همین‌طوری ادامه بدن.",
    "اگه عملی بشه، بازی عوض میشه.",
    "هنوز جزئیاتش کامل نیست ولی خودِ خبر مهمه.",
    "جزئیات بیشتر رو دنبال کنید، به‌روز می‌کنیم.",
    "ما که حسابی کنجکاو شدیم.",
]

HASHTAGS = {
    "ai": ["#هوش_مصنوعی", "#تکنولوژی", "#آینده"],
    "gadget": ["#گجت", "#تکنولوژی", "#موبایل"],
    "space": ["#فضا", "#تکنولوژی", "#آینده"],
    "default": ["#تکنولوژی", "#فناوری", "#خبرتک"],
}

# متن‌های تبلیغاتی/رابط کاربری — هرگز نباید وارد پست شوند
PROMO = re.compile(
    r"(newsletter|subscribe|subscription|sign ?up|email digest|your (email|inbox|feed|browser|device)"
    r"|homepage|cookie|privacy|terms of|all rights|click here|read more|share this|follow us"
    r"|podcast|sponsor(ed|ship)?|advertisement|discount|coupon|log ?in|register|download our"
    r"|we may earn|affiliate|leave a comment|posted in|filed under|tagged)",
    re.I)

DEFINITIONAL = re.compile(
    r"(,\s*(the|a|an)\s+\w+.{0,40}(of|show|program|series|host|founder|CEO|researcher|scientist|professor|company|startup))"
    r"|\b(who is|who was|which is|which was|known as|hosted by|founded by|created by|the creator of|"
    r"is a |is an |is the (host|founder|creator|program|show|series|company|startup))",
    re.I)

EVENTY = re.compile(
    r"\b(said|says|announced|launched|released|revealed|confirmed|plans to|will|is set to|"
    r"admitted|agreed|acquired|raised|unveiled|introduced|began|started|broke|reported)\b"
    r"|\d", re.I)


def load_state():
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        return {"used_urls": [], "used_titles": [], "last_post": 0}


def save_state(st):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")


def http_get(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (news reader)"})
    return urllib.request.urlopen(req, timeout=timeout).read()


def fetch_feed(url):
    root = ET.fromstring(http_get(url))
    items = []
    for it in root.iter():
        if it.tag.split("}")[-1] in ("item", "entry"):
            title = link = ""
            for ch2 in it:
                t2 = ch2.tag.split("}")[-1]
                if t2 == "title":
                    title = (ch2.text or "").strip()
                elif t2 == "link":
                    link = (ch2.get("href") or ch2.text or "").strip()
            if title and link:
                items.append((title, link))
    return items


def read_article(url):
    """کیست/چیست + چی شده + عکس واقعی — با فیلتر متن‌های بی‌ربط."""
    try:
        raw = http_get(url, timeout=15).decode("utf-8", "ignore")
    except Exception:
        return [], [], None
    img = None
    for pat in (r'property=["\']og:image["\']\s+content=["\']([^"\']+)',
                r'content=["\']([^"\']+)["\']\s+property=["\']og:image["\']',
                r'name=["\']twitter:image["\']\s+content=["\']([^"\']+)'):
        m = re.search(pat, raw, re.I)
        if m:
            img = html.unescape(m.group(1).strip())
            break
    if img:
        img = urllib.parse.urljoin(url, img)
    raw2 = re.sub(r"(?is)<(script|style|nav|footer|header|aside|form)[^>]*>.*?</\1>", " ", raw)
    paras = re.findall(r"(?is)<p[^>]*>(.*?)</p>", raw2)
    sents = []
    for idx, p in enumerate(paras[:12]):
        text = html.unescape(re.sub(r"<[^>]+>", " ", p))
        text = re.sub(r"\s+", " ", text).strip()
        for s in re.split(r"(?<=[.!?])\s+", text):
            s = s.strip()
            if not (45 <= len(s) <= 220):
                continue
            if PROMO.search(s) or any(x in s for x in (":", '"', "“", "”", "|", "©", "�")):
                continue
            if re.search(r"\b(\w+) \1\b", s, re.I):
                continue
            sents.append((idx, s))
    # جملات نزدیک به شروع مقاله = متن واقعیِ خبر
    defs = [s for i, s in sents if i < 6 and DEFINITIONAL.search(s)][:1]
    events = [s for i, s in sents if EVENTY.search(s) and s not in defs][:2]
    if not events:
        events = [s for i, s in sents if s not in defs][:1]
    return defs, events, img


def translate(text):
    """ترجمهٔ باکیفیت انگلیسی→فارسی: گوگل (gtx) اول، MyMemory پشتیبان."""
    if not re.search(r"[A-Za-z]{3,}", text):
        return text
    try:
        q = urllib.parse.quote(text[:1000])
        url = ("https://translate.googleapis.com/translate_a/single"
               f"?client=gtx&sl=en&tl=fa&dt=t&q={q}")
        r = json.loads(http_get(url, timeout=15))
        out = "".join(part[0] for part in r[0] if part and part[0])
        if out:
            return out
    except Exception:
        pass
    try:
        q = urllib.parse.quote(text[:450])
        r = json.loads(http_get(
            f"https://api.mymemory.translated.net/get?q={q}&langpair=en|fa", timeout=15))
        out = (r.get("responseData") or {}).get("translatedText", "")
        if out and "MYMEMORY" not in out.upper():
            return out
    except Exception:
        pass
    return ""


def is_persian(text):
    fa_n = len(re.findall(r"[\u0600-\u06FF]", text))
    return fa_n > len(text) * 0.3


def fa(text):
    return text if is_persian(text) else (translate(text) or text)


def norm_hash(s):
    return hashlib.sha1(re.sub(r"\W+", " ", s.lower()).encode()).hexdigest()[:16]


def pick_best(cands, st):
    used = set(st["used_urls"]) | set(st.get("used_hashes", []))
    scored = []
    for title, link, w in cands:
        h = norm_hash(title)
        if link in used or h in used:
            continue
        scored.append((w * 10 + sum(8 for k in WOW if k in title.lower()), title, link, h))
    scored.sort(key=lambda x: -x[0])
    return scored[0] if scored else None


def make_title(st):
    used = set(st["used_titles"])
    pool = [h for h in HOOKS if h not in used] or HOOKS
    hook = random.choice(pool)
    title = hook
    tries = 0
    while title in used and tries < 12:
        title = random.choice(HOOKS) + " " + random.choice(["🔥", "⚡", "💫", "✨", "👀"])
        tries += 1
    st["used_titles"].append(title)
    return title


def category(title):
    t = title.lower()
    if re.search(r"\b(ai|gpt|llm)\b", t) or any(k in t for k in ("هوش", "ربات", "robot", "model")):
        return "ai"
    if any(k in t for k in ("space", "nasa", "spacex", "فضا", "starship", "rocket", "orbit", "satellite", "missile")):
        return "space"
    if any(k in t for k in ("phone", "iphone", "galaxy", "گوشی", "laptop", "chip", "گجت")):
        return "gadget"
    return "default"


def compose(title, link, st):
    """تیتر انسانی ← سرخط فارسیِ واضح ← توضیح ← چی شده ← نظر ← امضا."""
    head = make_title(st)
    defs, events, img = read_article(link)

    headline = fa(title)  # سرخطِ فهمیدنی — همیشه
    expl = " ".join(x for x in (fa(s) for s in defs) if x)
    what = " ".join(x for x in (fa(s) for s in events) if x)

    body = ""
    if expl:
        body += f"{random.choice(LEADS)}\n{expl}\n\n"
    if what:
        body += f"{random.choice(TRANSITIONS)} {what}\n\n"
    if len(body) > 820:
        body = body[:820].rsplit(" ", 1)[0] + "…"

    opinion = random.choice(OPINION)
    tags = " ".join(HASHTAGS[category(title)])

    post_text = f"<b>{html.escape(head)}</b>\n\n"
    post_text += f"«<b>{html.escape(headline)}</b>»\n\n"
    post_text += html.escape(body)
    post_text += html.escape(opinion) + "\n\n"
    post_text += "⚡ <b>تک‌نیوز</b> | @teknews_farsi\n"
    post_text += tags
    return post_text, img


def _multipart(fields, file_field, filename, file_bytes):
    bound = "----tnews" + hashlib.sha1(str(time.time()).encode()).hexdigest()[:12]
    parts = []
    for k, v in fields.items():
        parts.append(f"--{bound}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode())
    parts.append((f"--{bound}\r\nContent-Disposition: form-data; name=\"{file_field}\"; "
                  f"filename=\"{filename}\"\r\nContent-Type: image/jpeg\r\n\r\n").encode()
                 + file_bytes + b"\r\n")
    parts.append(f"--{bound}--\r\n".encode())
    return b"".join(parts), bound


def post(text, img_url=None):
    """با عکس واقعیِ خودِ خبر (sendPhoto) یا بدون عکس (sendMessage)."""
    def send(api, payload, files=None):
        if files:
            body, bound = files
            req = urllib.request.Request(f"https://api.telegram.org/bot{TOKEN}/{api}", data=body,
                                         headers={"Content-Type": f"multipart/form-data; boundary={bound}"})
        else:
            req = urllib.request.Request(f"https://api.telegram.org/bot{TOKEN}/{api}",
                                         data=json.dumps(payload).encode(),
                                         headers={"Content-Type": "application/json"})
        return json.load(urllib.request.urlopen(req, timeout=25)).get("ok")

    if img_url:
        try:
            if send("sendPhoto", {"chat_id": CHANNEL, "photo": img_url,
                                  "caption": text[:1024], "parse_mode": "HTML"}):
                return True
        except Exception as e:
            print("photo-url-err", type(e).__name__)
        try:
            data = http_get(img_url, timeout=20)
            if data and len(data) < 9_500_000:
                body = _multipart({"chat_id": CHANNEL, "caption": text[:1024],
                                   "parse_mode": "HTML"}, "photo", "news.jpg", data)
                if send("sendPhoto", None, files=body):
                    return True
        except Exception as e:
            print("photo-up-err", type(e).__name__)
    return send("sendMessage", {"chat_id": CHANNEL, "text": text,
                                "parse_mode": "HTML", "disable_web_page_preview": True})


def main():
    if not TOKEN:
        print("NO_TOKEN"); return
    st = load_state()
    now = time.time()
    if now - st.get("last_post", 0) < MIN_GAP_SEC and "--force" not in sys.argv:
        print("GAP: wait", int(MIN_GAP_SEC - (now - st.get("last_post", 0))), "s")
        return

    cands = []
    for src, w, url in SOURCES:
        try:
            for title, link in fetch_feed(url)[:12]:
                cands.append((title, link, w))
        except Exception as e:
            print("feed-err", src, type(e).__name__)

    best = pick_best(cands, st)
    if not best:
        print("NOTHING_NEW"); return
    score, title, link, h = best

    text, img = compose(title, link, st)
    ok = post(text, img)
    print("POSTED" if ok else "POST_FAIL", "|", title[:60], "| img:", bool(img))
    if ok:
        st["used_urls"].append(link)
        st.setdefault("used_hashes", []).append(h)
        st["last_post"] = time.time()
        st["used_urls"] = st["used_urls"][-400:]
        st["used_hashes"] = st["used_hashes"][-400:]
        st["recent"] = (st.get("recent", []) + [re.sub(r"<[^>]+>", "", text)[:450]])[-5:]
        save_state(st)


if __name__ == "__main__":
    main()
