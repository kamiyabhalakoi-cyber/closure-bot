"""سازندهٔ docs/data.json برای مینی‌اپ نقشهٔ تعطیلی — از data/bot.db (sync، بدون وابستگی).

    python scripts/build_webapp_data.py
"""
import json
import os
import sqlite3
import sys
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app.provinces import PROVINCE_NAMES  # noqa: E402

TEHRAN = ZoneInfo("Asia/Tehran")

# جایگاه تقریبی استان‌ها روی شبکهٔ کاشی (x,y) — ۸×۵
LAYOUT = {
    "west_azarbaijan": (1, 0), "east_azarbaijan": (2, 0), "ardabil": (3, 0),
    "gilan": (4, 0), "mazandaran": (5, 0), "golestan": (6, 0),
    "khorasan_north": (7, 0),
    "kurdistan": (1, 1), "zanjan": (2, 1), "qazvin": (3, 1), "alborz": (4, 1),
    "tehran": (5, 1), "semnan": (6, 1), "khorasan_razavi": (7, 1),
    "kermanshah": (1, 2), "hamedan": (2, 2), "markazi": (3, 2), "qom": (4, 2),
    "isfahan": (5, 2), "yazd": (6, 2), "khorasan_south": (7, 2),
    "ilam": (1, 3), "lorestan": (2, 3), "chaharmahal": (3, 3),
    "kohgiluyeh": (4, 3), "fars": (5, 3), "kerman": (6, 3), "sistan": (7, 3),
    "khuzestan": (2, 4), "bushehr": (3, 4), "hormozgan": (5, 4),
}


def main() -> None:
    db_path = os.path.join(ROOT, "data", "bot.db")
    if not os.path.exists(db_path):
        print("data/bot.db یافت نشد — خروجی خالی نوشته می‌شود.")
        rows = []
    else:
        con = sqlite3.connect(db_path)
        con.row_factory = sqlite3.Row
        rows = con.execute("SELECT * FROM news ORDER BY id DESC LIMIT 50").fetchall()
        con.close()

    week_ago = (datetime.now(TEHRAN) - timedelta(days=7)).isoformat()
    prov_status: dict[str, str] = {k: "none" for k in PROVINCE_NAMES}
    prov_count: dict[str, int] = {k: 0 for k in PROVINCE_NAMES}

    news_out = []
    for r in rows:
        keys = [p for p in (r["provinces"] or "").split(",") if p in PROVINCE_NAMES]
        for k in keys:
            prov_count[k] += 1
            if r["kind"] == "closure" and (r["ts"] or "") >= week_ago:
                prov_status[k] = "closed"
            elif prov_status[k] == "none":
                prov_status[k] = "warning"
        news_out.append({
            "title": (r["title"] or r["text"] or "")[:120],
            "text": (r["text"] or "")[:220],
            "url": r["url"] or "",
            "source": r["source"] or "",
            "kind": r["kind"] or "closure",
            "provinces": [PROVINCE_NAMES.get(k, k) for k in keys],
            "province_keys": keys,
            "ts": r["ts"] or "",
        })

    provinces_out = []
    for k, name in PROVINCE_NAMES.items():
        x, y = LAYOUT.get(k, (0, 0))
        provinces_out.append({
            "key": k, "name": name, "x": x, "y": y,
            "status": prov_status[k], "count": prov_count[k],
        })

    payload = {
        "updated": datetime.now(TEHRAN).isoformat(),
        "provinces": provinces_out,
        "news": news_out[:30],
        "stats": {
            "closed": sum(1 for p in provinces_out if p["status"] == "closed"),
            "warning": sum(1 for p in provinces_out if p["status"] == "warning"),
            "total_news": len(rows),
        },
    }
    out = os.path.join(ROOT, "docs", "data.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    print(f"docs/data.json نوشته شد: {len(news_out)} خبر، {payload['stats']['closed']} استان تعطیل")


if __name__ == "__main__":
    main()
