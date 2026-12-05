# -*- coding: utf-8 -*-
"""🚀 موتور اخبار تک — @teknews_farsi

از معتبرترین منابع RSS می‌گیرد → ضدتکرار → «بهترین» را انتخاب می‌کند →
تیتر فارسیِ رندومِ غیرتکراری می‌سازد → با نام منبع در کانال پست می‌کند.
اجرا: هر ۵ دقیقه از GitHub Actions (سقف پست: هر ۳۰ دقیقه ۱ پست).
"""
import hashlib
import html
import json
import os
import random
import re
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "data" / "tech_state.json"

# خواندن .env اگر متغیرها ست نشده باشند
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
    ("Zoomit", 4, "https://www.zoomit.com/rss/"),
    ("Digiato", 4, "https://digiato.com/rss"),
    ("آی‌تی‌ایران", 3, "https://itiran.com/rss"),
]

WOW = ["ai", "gpt", "quantum", "breakthrough", "revolution", "first", "leak", "official",
       "launch", "record", "billion", "humanoid", "robot", "spacex", "nasa", "chip",
       "apple", "google", "openai", "tesla", "بهترین", "مهم", "بزرگ"]

# قالب‌های تیتر رندوم — هر پست یکی، بدون تکرار
HOOKS = [
    "این خبر گوشی را از دستت می‌اندازد 😳",
    "و بالاخره اتفاق افتاد… 💥",
    "تکنولوژی امروز دیوانه‌کننده است 🤯",
    "خبری که منتظرش بودیم بالاخره رسید 🔥",
    "بدون اغراق، خبر بزرگ امروز همین است ⚡",
    "اگر این خبر را نبینی از دستش داده‌ای 👀",
    "بازار تک امروز حسابی داغ شد 🌡️",
    "یک قدم دیگر به آینده نزدیک‌تر شدیم 🚀",
    "این یکی واقعاً شوکه‌کننده بود 😱",
    "همهٔ تیترهای امروز را کنار بگذار؛ این مهم‌ترین است 🏆",
    "آینده زودتر از چیزی که فکر می‌کردی رسید 🔮",
    "دنیای فناوری باز هم غافلگیرمان کرد ✨",
    "این خبر برای عاشقان تک ضروری است 💡",
    "کار بزرگی انجام شد؛ ببین چه شده 👇",
    "تیتر اول دنیای تک امروز 📰",
    "یک خبر «نگاه‌کن» واقعی 👁️",
    "وقتی تکنولوژی جدی می‌شود ⚙️",
    "خبر داغ این ساعت‌ها ☕",
    "این را ببین و برای رفیقت هم بفرست 📲",
    "چیزی که همه می‌گفتند غیرممکن است، شد 🧨",
    "مرز جدید فناوری جابه‌جا شد 🗺️",
    "امروز یک تیتر تاریخی دیگر ثبت شد 📌",
    "دنیای گجت‌ها امروز بی‌قرار است 📱",
    "خبری که بحث‌های امشب را می‌سازد 💬",
    "این یکی را واقعاً باید دانست 🧠",
    "فناوری امروز نفس‌گیر شد 😮‍💨",
    "یک غافلگیری تمام‌عیار از دنیای تک 🎁",
    "صدای انقلاب فناوری را می‌شنوی؟ 📢",
    "خبر خوبِ امروز برای آینده‌نگر‌ها 🌅",
    "این اتفاق بازی را عوض می‌کند ♟️",
]

HASHTAGS = {
    "ai": ["#هوش_مصنوعی", "#تکنولوژی", "#آینده"],
    "gadget": ["#گجت", "#تکنولوژی", "#موبایل"],
    "space": ["#فضا", "#ناسا", "#تکنولوژی"],
    "default": ["#تکنولوژی", "#فناوری", "#خبرتک"],
}


def load_state():
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        return {"used_urls": [], "used_titles": [], "last_post": 0}


def save_state(st):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")


def fetch_feed(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 technews/1.0"})
    data = urllib.request.urlopen(req, timeout=20).read()
    root = ET.fromstring(data)
    items = []
    for it in root.iter():
        tag = it.tag.split("}")[-1]
        if tag in ("item", "entry"):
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


def norm_hash(s):
    s = re.sub(r"\W+", " ", s.lower())
    return hashlib.sha1(s.encode()).hexdigest()[:16]


def pick_best(cands, st):
    used = set(st["used_urls"]) | set(st.get("used_hashes", []))
    scored = []
    for title, link, src, w in cands:
        h = norm_hash(title)
        if link in used or h in used:
            continue
        score = w * 10 + sum(8 for k in WOW if k in title.lower())
        scored.append((score, title, link, src, h))
    scored.sort(key=lambda x: -x[0])
    return scored[0] if scored else None


def make_title(st, src):
    used = set(st["used_titles"])
    pool = [h for h in HOOKS if h not in used]
    if not pool:
        st["used_titles"] = []
        pool = HOOKS
    hook = random.choice(pool)
    shapes = [
        hook,
        hook + "\n" + random.choice(["👇", "—", "»"]),
        random.choice(["⚡ ", "🔥 ", "🚀 ", "💥 "]) + hook,
    ]
    title = random.choice(shapes)
    tries = 0
    while title in used and tries < 10:
        title = random.choice(HOOKS) + " " + random.choice(["⚡", "🔥", "💫", "✨"])
        tries += 1
    st["used_titles"].append(title)
    return title


def category(title):
    t = title.lower()
    if any(k in t for k in ("ai", "gpt", "هوش", "ربات", "robot", "model")):
        return "ai"
    if any(k in t for k in ("space", "nasa", "spacex", "فضا", "ماه", "starship")):
        return "space"
    if any(k in t for k in ("phone", "iphone", "galaxy", "گوشی", "laptop", "chip", "گجت")):
        return "gadget"
    return "default"


def post(text):
    body = json.dumps({"chat_id": CHANNEL, "text": text, "parse_mode": "HTML",
                       "disable_web_page_preview": False}).encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{TOKEN}/sendMessage",
                                data=body, headers={"Content-Type": "application/json"})
    r = json.load(urllib.request.urlopen(req, timeout=20))
    return r.get("ok")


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
                cands.append((title, link, src, w))
        except Exception as e:
            print("feed-err", src, type(e).__name__)

    best = pick_best(cands, st)
    if not best:
        print("NOTHING_NEW"); return
    score, title, link, src, h = best

    gen = make_title(st, src)
    cats = category(title)
    tags = " ".join(HASHTAGS[cats])
    post_html = (
        f"<b>{html.escape(gen)}</b>\n\n"
        f"{html.escape(title)}\n\n"
        f"🔗 <a href=\"{html.escape(link, quote=True)}\">ادامهٔ خبر</a>\n"
        f"📰 منبع: <b>{html.escape(src)}</b>\n\n"
        f"{tags}"
    )
    ok = post(post_html)
    print("POSTED" if ok else "POST_FAIL", "|", src, "|", title[:60])
    if ok:
        st["used_urls"].append(link)
        st.setdefault("used_hashes", []).append(h)
        st["last_post"] = time.time()
        st["used_urls"] = st["used_urls"][-400:]
        st["used_hashes"] = st["used_hashes"][-400:]
        save_state(st)


if __name__ == "__main__":
    main()
