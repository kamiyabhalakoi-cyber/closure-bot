"""پیش‌بینی ریسک تعطیلی از روی هواشناسی (Open-Meteo — رایگان، بدون کلید)."""
from __future__ import annotations

import json
import logging
import urllib.parse
import urllib.request

from .geo import PROVINCE_CENTERS

log = logging.getLogger(__name__)

WX_URL = "https://api.open-meteo.com/v1/forecast"
AQ_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"


def assess_risk(snow: float, precip: float, tmin: float, wind: float, pm25: float) -> tuple[str, str]:
    """(سطح ریسک، دلیل فارسی) بر اساس شاخص‌های فردا."""
    if pm25 >= 150:
        return ("high", "آلودگی شدید هوا")
    if snow >= 5:
        return ("high", "بارش شدید برف")
    if precip >= 15:
        return ("high", "بارش شدید باران")
    if snow >= 2:
        return ("medium", "بارش برف")
    if precip >= 8:
        return ("medium", "بارش باران")
    if tmin <= -10:
        return ("medium", "سرمای شدید / یخبندان")
    if wind >= 90:
        return ("medium", "باد شدید / گردوخاک")
    if pm25 >= 100:
        return ("medium", "آلودگی هوا")
    return ("low", "")


def _urls() -> tuple[str, str]:
    lats = ",".join(str(v[0]) for v in PROVINCE_CENTERS.values())
    lons = ",".join(str(v[1]) for v in PROVINCE_CENTERS.values())
    q = urllib.parse.urlencode({
        "latitude": lats, "longitude": lons,
        "daily": "snowfall_sum,precipitation_sum,temperature_2m_min,wind_gusts_10m_max",
        "timezone": "Asia/Tehran", "forecast_days": 2,
    })
    q2 = urllib.parse.urlencode({
        "latitude": lats, "longitude": lons,
        "hourly": "pm2_5", "timezone": "Asia/Tehran", "forecast_days": 2,
    })
    return f"{WX_URL}?{q}", f"{AQ_URL}?{q2}"


def _parse(payload_wx, payload_aq) -> dict[str, dict]:
    keys = list(PROVINCE_CENTERS)
    out: dict[str, dict] = {}
    wx_list = payload_wx if isinstance(payload_wx, list) else [payload_wx]
    aq_list = payload_aq if isinstance(payload_aq, list) else [payload_aq]
    for i, key in enumerate(keys):
        try:
            daily = (wx_list[i] if i < len(wx_list) else {}).get("daily", {})
            def day1(name, default=0.0):
                vals = daily.get(name) or [default, default]
                return float(vals[1] if len(vals) > 1 else vals[0])
            snow, precip = day1("snowfall_sum"), day1("precipitation_sum")
            tmin, wind = day1("temperature_2m_min", 10), day1("wind_gusts_10m_max", 0)
            pm25 = 0.0
            if i < len(aq_list):
                hourly = (aq_list[i].get("hourly") or {})
                vals = hourly.get("pm2_5") or []
                # حداکثر فردا (نیمهٔ دوم آرای ۴۸ساعته)
                pm25 = max(vals[24:]) if len(vals) > 24 else (max(vals) if vals else 0.0)
            risk, reason = assess_risk(snow, precip, tmin, wind, float(pm25 or 0))
            out[key] = {"risk": risk, "reason": reason,
                        "snow": round(snow, 1), "precip": round(precip, 1),
                        "tmin": round(tmin, 1), "pm25": round(float(pm25 or 0))}
        except Exception as e:  # noqa: BLE001
            log.warning("weather parse for %s failed: %s", key, e)
            out[key] = {"risk": "low", "reason": ""}
    return out


def fetch_weather_sync(timeout: int = 20) -> dict[str, dict]:
    """نسخهٔ همگام (برای اسکریپت‌ها)."""
    wx_url, aq_url = _urls()
    try:
        with urllib.request.urlopen(wx_url, timeout=timeout) as r:
            wx = json.loads(r.read())
        try:
            with urllib.request.urlopen(aq_url, timeout=timeout) as r:
                aq = json.loads(r.read())
        except Exception:  # noqa: BLE001
            aq = {}
        return _parse(wx, aq)
    except Exception as e:  # noqa: BLE001
        log.warning("weather fetch failed: %s", e)
        return {k: {"risk": "low", "reason": ""} for k in PROVINCE_CENTERS}


async def fetch_weather_async() -> dict[str, dict]:
    """نسخهٔ ناهمگام (برای حلقهٔ ربات)."""
    import aiohttp

    wx_url, aq_url = _urls()
    try:
        async with aiohttp.ClientSession() as s:
            async with s.get(wx_url, timeout=aiohttp.ClientTimeout(total=15)) as r:
                wx = await r.json()
            try:
                async with s.get(aq_url, timeout=aiohttp.ClientTimeout(total=15)) as r:
                    aq = await r.json()
            except Exception:  # noqa: BLE001
                aq = {}
        return _parse(wx, aq)
    except Exception as e:  # noqa: BLE001
        log.warning("weather fetch failed: %s", e)
        return {k: {"risk": "low", "reason": ""} for k in PROVINCE_CENTERS}
