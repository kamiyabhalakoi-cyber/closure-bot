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

from app.extractor import classify_reliability, detect_category, detect_effect, detect_levels, detect_urgent  # noqa: E402
from app.geo import PROVINCE_CENTERS  # noqa: E402
from app.provinces import PROVINCE_NAMES, detect_cities  # noqa: E402
from app.weather import fetch_weather_sync  # noqa: E402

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

LAYERS = ("madrasa", "daneshgah", "edari")


def main() -> None:
    db_path = os.path.join(ROOT, "data", "bot.db")
    if not os.path.exists(db_path):
        print("data/bot.db یافت نشد — خروجی خالی نوشته می‌شود.")
        rows = []
    else:
        con = sqlite3.connect(db_path)
        con.row_factory = sqlite3.Row
        rows = con.execute("SELECT * FROM news ORDER BY id DESC LIMIT 200").fetchall()
        con.close()

    week_ago = (datetime.now(TEHRAN) - timedelta(days=7)).isoformat()
    prov_status: dict[str, str] = {k: "none" for k in PROVINCE_NAMES}
    layer_status: dict[str, dict[str, str]] = {
        c: {k: "none" for k in PROVINCE_NAMES} for c in LAYERS}
    prov_count: dict[str, int] = {k: 0 for k in PROVINCE_NAMES}
    daily: dict[str, int] = {}

    # آرای کاربران (در صورت وجود جدول)
    votes: dict[int, tuple[int, int]] = {}
    try:
        con = sqlite3.connect(db_path)
        con.row_factory = sqlite3.Row
        for v in con.execute("SELECT news_id, vote, COUNT(*) AS n FROM votes GROUP BY news_id, vote"):
            ok, no = votes.get(v["news_id"], (0, 0))
            if v["vote"] == "ok":
                ok += v["n"]
            else:
                no += v["n"]
            votes[v["news_id"]] = (ok, no)
        con.close()
    except Exception:  # noqa: BLE001
        pass

    news_out = []
    for r in rows:
        text = r["text"] or ""
        cat = detect_category(text)
        keys = [p for p in (r["provinces"] or "").split(",") if p in PROVINCE_NAMES]
        recent_closure = r["kind"] == "closure" and (r["ts"] or "") >= week_ago
        for k in keys:
            prov_count[k] += 1
            if recent_closure:
                prov_status[k] = "closed"
                if cat in layer_status:
                    layer_status[cat][k] = "closed"
            elif prov_status[k] == "none":
                prov_status[k] = "warning"
                if cat in layer_status and layer_status[cat][k] == "none":
                    layer_status[cat][k] = "warning"
        if r["kind"] == "closure":
            day = (r["ts"] or "")[:10]
            if day:
                daily[day] = daily.get(day, 0) + 1
        news_out.append({
            "title": (r["title"] or text)[:120],
            "text": text[:220],
            "url": r["url"] or "",
            "source": r["source"] or "",
            "kind": r["kind"] or "closure",
            "category": cat,
            "reliability": classify_reliability(text),
            "levels": detect_levels(text),
            "effect": detect_effect(text),
            "urgent": detect_urgent(text),
            "votes_ok": votes.get(r["id"], (0, 0))[0],
            "votes_no": votes.get(r["id"], (0, 0))[1],
            "cities": [c for c, _p in detect_cities(text)][:4],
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
            "layers": {c: layer_status[c][k] for c in LAYERS},
        })

    chart = []
    for i in range(29, -1, -1):
        d = (datetime.now(TEHRAN) - timedelta(days=i)).date().isoformat()
        chart.append({"date": d, "count": daily.get(d, 0)})

    top = [{"name": PROVINCE_NAMES[k], "count": c}
           for k, c in sorted(prov_count.items(), key=lambda kv: -kv[1])[:8] if c]

    weather = fetch_weather_sync()
    for p in provinces_out:
        w = weather.get(p["key"], {})
        p["weather"] = {"risk": w.get("risk", "low"), "reason": w.get("reason", "")}

    # شهرهای هر استان + نتایج نظرسنجی «واقعاً تعطیل بود؟»
    from app.provinces import CITY_TO_PROVINCE  # noqa: E402

    cities_by_province: dict[str, list[str]] = {}
    for city, pk in CITY_TO_PROVINCE.items():
        cities_by_province.setdefault(pk, []).append(city)
    verifications = []
    try:
        con3 = sqlite3.connect(os.path.join(ROOT, "data", "bot.db"))
        cur = con3.execute("SELECT key, value FROM settings WHERE key LIKE 'verifc:%'")
        agg: dict[str, dict[str, int]] = {}
        for k, v in cur.fetchall():
            parts = (k or "").split(":")
            if len(parts) != 3:
                continue
            agg.setdefault(parts[1], {})[parts[2]] = int(v or 0)
        for d in sorted(agg, reverse=True)[:14]:
            verifications.append({"date": d, "yes": agg[d].get("y", 0), "no": agg[d].get("n", 0)})
        con3.close()
    except Exception:
        pass

    payload = {
        "updated": datetime.now(TEHRAN).isoformat(),
        "provinces": provinces_out,
        "centers": {k: list(v) for k, v in PROVINCE_CENTERS.items()},
        "cities_by_province": cities_by_province,
        "verifications": verifications,
        "weather": weather,
        "news": news_out[:50],
        "chart": chart,
        "top": top,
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
