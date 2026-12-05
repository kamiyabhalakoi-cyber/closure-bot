# -*- coding: utf-8 -*-
"""🤖 ربات تک‌نیوز — @teknews_farsi_bot — پاسخ ۲۴/۷

هر ۵ دقیقه در GitHub Actions به مدت ۱۷۰ ثانیه روی getUpdates می‌نشیند و
به کاربران پاسخ می‌دهد؛ تلگرام آپدیت‌ها را بین پنجره‌ها نگه می‌دارد ⟹ ۲۴/۷.
"""
import json
import os
import re
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "data" / "tech_state.json"

if not os.environ.get("TECH_NEWS_BOT_TOKEN"):
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.strip().startswith("#"):
            k, _, v = line.partition("=")
            os.environ.setdefault(k.strip(), v.strip())

TOKEN = os.environ.get("TECH_NEWS_BOT_TOKEN", "").strip()
API = f"https://api.telegram.org/bot{TOKEN}"

WELCOME = (
    "سلام! 👋\n"
    "من ربات تک‌نیوزم ⚡\n\n"
    "توی کانال @teknews_farsi هر روز بهترین و تازه‌ترین‌های دنیای تکنولوژی "
    "رو می‌ذاریم — با تحلیل و به سبک خودمون.\n\n"
    "دستورها:\n"
    "/latest — آخرین خبرها\n"
    "/help — راهنما"
)


def api_call(method, payload):
    req = urllib.request.Request(f"{API}/{method}", data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=30))


def send(chat_id, text):
    try:
        api_call("sendMessage", {"chat_id": chat_id, "text": text})
    except Exception as e:
        print("send-err", type(e).__name__)


def handle(msg):
    text = (msg.get("text") or "").strip()
    chat = msg["chat"]["id"]
    if text.startswith("/start"):
        send(chat, WELCOME)
    elif text.startswith("/latest"):
        try:
            st = json.loads(STATE.read_text(encoding="utf-8"))
            recent = st.get("recent", [])
        except Exception:
            recent = []
        if recent:
            parts = ["آخرین خبرهای تک‌نیوز ⚡\n"]
            for i, p in enumerate(recent[-3:], 1):
                parts.append(f"{i}️⃣ " + p[:450])
            send(chat, "\n\n".join(parts))
        else:
            send(chat, "فعلاً خبر تازه‌ای نیست — به‌زودی 🙌")
    elif text.startswith("/help"):
        send(chat, "🔹 /latest — آخرین خبرها\n🔹 کانال: @teknews_farsi\nهر ۳۰ دقیقه خبر تازه در کانال ⚡")
    else:
        send(chat, "متوجه نشدم 😅 یه سر به /start بزن.")


def main():
    window = 170
    if "--window" in sys.argv:
        window = int(sys.argv[sys.argv.index("--window") + 1])
    if not TOKEN:
        print("NO_TOKEN"); return

    try:
        st = json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        st = {}
    offset = st.get("bot_offset", 0)
    deadline = time.time() + window
    handled = 0
    while time.time() < deadline:
        try:
            ups = api_call("getUpdates", {"timeout": 20, "offset": offset,
                                          "allowed_updates": ["message"]})
            for u in ups.get("result", []):
                offset = u["update_id"] + 1
                msg = u.get("message") or {}
                if msg.get("text"):
                    handle(msg)
                    handled += 1
        except Exception as e:
            print("poll-err", type(e).__name__, flush=True)
            time.sleep(3)
    st["bot_offset"] = offset
    try:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass
    print("window done, handled:", handled, "offset:", offset)


if __name__ == "__main__":
    main()
