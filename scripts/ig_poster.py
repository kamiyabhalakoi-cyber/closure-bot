"""پوستر اینستاگرام — ورود با رمز کاربر (instagrapi) + انتشار زمان‌بندی صف.

⚠️ هشدار: استفاده از API غیررسمی اینستاگرام مغایر ToS است و ریسک بن/اکشن
دارد — با آگاهی و پذیرش کاربر. رمز فقط از env خوانده می‌شود (هرگز در ریپو).
اگر اینستاگرام اکشن/چالش گرفت → فوری متوقف و به Meta Business Suite برگرد.
"""
from __future__ import annotations

import json
import logging
import os
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

TEHRAN = ZoneInfo("Asia/Tehran")
log = logging.getLogger("ig")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
QUEUE_PATH = os.path.join(ROOT, "content", "ig_queue.json")
STATE_PATH = os.path.join(ROOT, "content", "ig_state.json")


def load_queue() -> dict:
    with open(QUEUE_PATH, encoding="utf-8") as f:
        return json.load(f)


def load_state() -> dict:
    try:
        with open(STATE_PATH, encoding="utf-8") as f:
            return json.load(f)
    except Exception:  # noqa: BLE001
        return {"posted": {}, "last_error": ""}


def save_state(state: dict) -> None:
    with open(STATE_PATH, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=1)


def due_items(queue: dict, state: dict, now: datetime | None = None) -> list[dict]:
    """آیتم‌های سررسیده: slot ساعت رسیده + امروز پست نشده."""
    now = now or datetime.now(TEHRAN)
    today = now.date().isoformat()
    out = []
    for it in queue.get("items", []):
        if state.get("posted", {}).get(it["id"]) == today:
            continue
        if now.hour >= int(it.get("slot", 12)):
            out.append(it)
    return out[:1]  # هر نوبت فقط یک پست


def build_caption(it: dict) -> str:
    tags = " ".join(it.get("hashtags", []))
    return f"{it['title']}\n\n{it['body']}\n\n{tags}".strip()


def post_item(it: dict, handle: str) -> str:
    """کارت را می‌سازد و با instagrapi پست می‌کند (نیازمند IG_USERNAME/IG_PASSWORD)."""
    from ig_card import make_ig_card  # noqa: PLC0415

    out = os.path.join(ROOT, "content", f"ig_{it['id']}.png")
    make_ig_card(it["title"], it["body"], theme=it.get("theme", "fun"),
                 handle=handle, out=out)

    from instagrapi import Client  # noqa: PLC0415

    cl = Client()
    session_file = os.path.join(ROOT, "content", "ig_session.json")
    user = os.environ.get("IG_USERNAME", "")
    pw = os.environ.get("IG_PASSWORD", "")
    if not user or not pw:
        raise RuntimeError("IG_USERNAME/IG_PASSWORD تنظیم نشده")
    if os.path.exists(session_file):
        cl.load_settings(session_file)
        cl.login(user, pw)
    else:
        cl.login(user, pw)
        cl.dump_settings(session_file)
    cl.photo_upload(out, build_caption(it))
    return out


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    queue, state = load_queue(), load_state()
    due = due_items(queue, state)
    if not due:
        print("صف خالی است — پست امروز قبلاً رفته.")
        return 0
    it = due[0]
    handle = queue.get("handle", "@akhbare_tatili_iran_news")
    try:
        out = post_item(it, handle)
        state.setdefault("posted", {})[it["id"]] = datetime.now(TEHRAN).date().isoformat()
        state["last_error"] = ""
        save_state(state)
        print(f"✅ پست شد: {it['id']} — {out}")
        return 0
    except Exception as e:  # noqa: BLE001
        state["last_error"] = f"{datetime.now(TEHRAN).isoformat()} {e}"
        save_state(state)
        print(f"❌ خطا: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
