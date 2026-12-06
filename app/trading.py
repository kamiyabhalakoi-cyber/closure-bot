"""محاسبه‌گر محافظه‌کارانهٔ پلن معاملاتی؛ بدون دریافت داده از بیرون."""
from __future__ import annotations

import html
import json
import math
from datetime import datetime
from typing import Any


class TradeDataError(ValueError):
    """دادهٔ ارسالی ناقص یا ناسازگار است."""


def _number(value: Any, label: str, optional: bool = False) -> float | None:
    if value is None and optional:
        return None
    if isinstance(value, bool):
        raise TradeDataError(f"{label}: باید عدد باشد")
    try:
        value = float(value)
    except (TypeError, ValueError):
        raise TradeDataError(f"{label}: باید عدد باشد") from None
    if not math.isfinite(value):
        raise TradeDataError(f"{label}: عدد معتبر نیست")
    return value


def validate_payload(raw: str | dict[str, Any]) -> dict[str, Any]:
    try:
        p = json.loads(raw) if isinstance(raw, str) else raw
    except json.JSONDecodeError as exc:
        raise TradeDataError(f"JSON معتبر نیست (خط {exc.lineno})") from None
    if not isinstance(p, dict):
        raise TradeDataError("ورودی باید JSON object باشد")
    for key in ("symbol", "timeframe", "entry_timeframe", "style", "balance", "risk_pct", "candles", "setup", "timing"):
        if key not in p:
            raise TradeDataError(f"فیلد الزامی جا افتاده: {key}")
    if p["timeframe"] not in ("1d", "4h", "1h") or p["entry_timeframe"] not in ("1d", "4h", "1h"):
        raise TradeDataError("timeframe و entry_timeframe باید 1d، 4h یا 1h باشند")
    p["symbol"] = str(p["symbol"]).strip()
    p["style"] = str(p["style"]).strip()
    if not p["symbol"] or len(p["symbol"]) > 30 or not p["style"] or len(p["style"]) > 30:
        raise TradeDataError("نماد یا سبک نامعتبر است")
    p["balance"] = _number(p["balance"], "balance")
    p["risk_pct"] = _number(p["risk_pct"], "risk_pct")
    if p["balance"] <= 0 or not 0 < p["risk_pct"] <= 5:
        raise TradeDataError("بالانس باید مثبت و درصد ریسک بین ۰ تا ۵ باشد")

    if not isinstance(p["candles"], dict):
        raise TradeDataError("candles باید آبجکت تایم‌فریم‌ها باشد")
    for tf in ("1d", "4h", "1h"):
        items = p["candles"].get(tf)
        if not isinstance(items, list) or len(items) < 20:
            raise TradeDataError(f"برای {tf} حداقل ۲۰ کندل OHLCV لازم است")
        if len(items) > 500:
            raise TradeDataError(f"برای {tf} حداکثر ۵۰۰ کندل مجاز است")
        clean = []
        previous_time = None
        for i, c in enumerate(items):
            if not isinstance(c, dict):
                raise TradeDataError(f"کندل {i + 1} در {tf} باید object باشد")
            stamp = c.get("time")
            if not isinstance(stamp, str):
                raise TradeDataError(f"کندل {i + 1} در {tf} باید time به‌صورت ISO-8601 داشته باشد")
            try:
                parsed_time = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
            except ValueError:
                raise TradeDataError(f"زمان کندل {i + 1} در {tf} معتبر نیست") from None
            if parsed_time.utcoffset() is None:
                raise TradeDataError(f"زمان کندل {i + 1} در {tf} باید شامل timezone باشد")
            if previous_time is not None and parsed_time <= previous_time:
                raise TradeDataError(f"ترتیب/زمان کندل‌ها در {tf} باید صعودی و بدون تکرار باشد")
            previous_time = parsed_time
            r = {k: _number(c.get(k), f"{tf}[{i}].{k}") for k in ("open", "high", "low", "close", "volume")}
            r["time"] = stamp
            if r["low"] <= 0 or r["high"] <= 0 or r["volume"] < 0 or r["low"] > min(r["open"], r["close"]) or r["high"] < max(r["open"], r["close"]) or r["low"] > r["high"]:
                raise TradeDataError(f"OHLCV ناسازگار در کندل {i + 1} از {tf}")
            clean.append(r)
        p["candles"][tf] = clean

    setup = p["setup"]
    if not isinstance(setup, dict) or str(setup.get("direction", "")).upper() not in ("BUY", "SELL"):
        raise TradeDataError("setup.direction باید BUY یا SELL باشد")
    setup["direction"] = str(setup["direction"]).upper()
    for key in ("entry", "stop_loss", "win_probability"):
        if key not in setup:
            raise TradeDataError(f"فیلد setup.{key} الزامی است")
        setup[key] = _number(setup[key], f"setup.{key}")
    if setup["entry"] <= 0 or setup["stop_loss"] <= 0 or not 0 < setup["win_probability"] <= 70:
        raise TradeDataError("ورود/حدضرر باید مثبت و احتمال ورودی بین صفر تا ۷۰٪ باشد")
    tps = setup.get("take_profits")
    if not isinstance(tps, list) or not 2 <= len(tps) <= 3:
        raise TradeDataError("setup.take_profits باید ۲ یا ۳ سطح داشته باشد")
    setup["take_profits"] = [_number(x, f"take_profits[{i}]") for i, x in enumerate(tps)]
    if not isinstance(setup.get("trigger"), str) or not setup["trigger"].strip() or len(setup["trigger"]) > 500:
        raise TradeDataError("setup.trigger باید متن کوتاه (حداکثر ۵۰۰ نویسه) باشد")

    p["point_value_per_unit"] = _number(p.get("point_value_per_unit"), "point_value_per_unit", True)
    if p["point_value_per_unit"] is not None and p["point_value_per_unit"] <= 0:
        raise TradeDataError("point_value_per_unit باید مثبت باشد")
    indicators = p.get("indicators", {})
    if not isinstance(indicators, dict):
        raise TradeDataError("indicators باید object باشد")
    for key in ("atr", "rsi", "ema_fast", "ema_slow", "macd", "macd_signal", "relative_volume"):
        if indicators.get(key) is not None:
            indicators[key] = _number(indicators[key], f"indicators.{key}")
    if indicators.get("atr") is not None and indicators["atr"] <= 0:
        raise TradeDataError("ATR باید مثبت باشد")
    p["indicators"] = indicators
    timing = p["timing"]
    if not isinstance(timing, dict) or not all(k in timing for k in ("session", "weekend", "high_impact_news_within_hours")):
        raise TradeDataError("timing باید session، weekend و high_impact_news_within_hours داشته باشد")
    if not isinstance(timing["weekend"], bool) or not isinstance(timing["high_impact_news_within_hours"], bool):
        raise TradeDataError("فیلدهای weekend و high_impact_news_within_hours باید true/false باشند")
    if not isinstance(timing["session"], str) or len(timing["session"]) > 32:
        raise TradeDataError("timing.session باید متنی کوتاه باشد")
    return p


def _structure(candles: list[dict[str, float]]) -> tuple[str, float, float]:
    prev, last = candles[-11:-6], candles[-5:]
    ph, pl = max(x["high"] for x in prev), min(x["low"] for x in prev)
    rh, rl = max(x["high"] for x in last), min(x["low"] for x in last)
    if rh > ph and rl > pl:
        return "HH/HL صعودی", rl, rh
    if rh < ph and rl < pl:
        return "LH/LL نزولی", rl, rh
    return "مختلط/رنج", rl, rh


def _fmt(n: float) -> str:
    return f"{n:.8g}"


def analyze(raw: str | dict[str, Any]) -> tuple[str, dict[str, Any]]:
    p = validate_payload(raw)
    setup, ind, candles = p["setup"], p["indicators"], p["candles"]
    buy = setup["direction"] == "BUY"
    htf, _, _ = _structure(candles["1d"])
    main, _, _ = _structure(candles[p["timeframe"]])
    ent_struct, sup, res = _structure(candles[p["entry_timeframe"]])
    entry, stop, tps = setup["entry"], setup["stop_loss"], setup["take_profits"]
    if stop >= entry if buy else stop <= entry:
        raise TradeDataError("جهت حدضرر با BUY/SELL سازگار نیست")
    distance = abs(entry - stop)
    rr = [((tp - entry) if buy else (entry - tp)) / distance for tp in tps]
    if any(x <= 0 for x in rr):
        raise TradeDataError("تارگت‌ها باید در جهت معامله باشند")
    data = candles[p["entry_timeframe"]]
    atr = ind.get("atr")
    if atr is None:
        ranges = []
        for i in range(-14, 0):
            c, prev = data[i], data[i - 1]
            ranges.append(max(c["high"] - c["low"], abs(c["high"] - prev["close"]), abs(c["low"] - prev["close"])))
        atr = sum(ranges) / len(ranges)
    risk_cash = p["balance"] * p["risk_pct"] / 100
    mult = p["point_value_per_unit"]
    size = risk_cash / (distance * mult) if mult else None

    points = {"ساختار HTF": 0, "ناحیه/نقدینگی": 0, "مومنتوم و حجم": 0, "مشتقات/احساسات": 0, "ماکرو": 0, "ریسک‌به‌ریوارد": 0, "زمان/خبر": 0}
    aligned = lambda s: ("صعودی" in s and buy) or ("نزولی" in s and not buy)
    points["ساختار HTF"] = 20 if aligned(htf) and aligned(main) else 10 if aligned(htf) or aligned(main) else 0
    near_level = abs(entry - (sup if buy else res)) <= atr
    level_distance = abs(entry - (sup if buy else res))
    points["ناحیه/نقدینگی"] = 20 if near_level else 8 if level_distance <= 2 * atr else 0
    avg_vol = sum(c["volume"] for c in data[-20:-1]) / 19
    rel_vol = ind.get("relative_volume", data[-1]["volume"] / avg_vol if avg_vol else None)
    ema_ok = ind.get("ema_fast") is not None and ind.get("ema_slow") is not None and ((ind["ema_fast"] > ind["ema_slow"]) == buy)
    rsi = ind.get("rsi")
    rsi_ok = rsi is not None and (45 <= rsi <= 70 if buy else 30 <= rsi <= 55)
    macd_ok = ind.get("macd") is not None and ind.get("macd_signal") is not None and ((ind["macd"] > ind["macd_signal"]) == buy)
    points["مومنتوم و حجم"] = 15 if ema_ok and rsi_ok and macd_ok and rel_vol is not None and rel_vol >= 1 else 5 if rel_vol is not None and rel_vol >= 1 else 0
    bias = {"BUY": {"buy", "bullish", "صعودی"}, "SELL": {"sell", "bearish", "نزولی"}}
    derivatives = p.get("derivatives", {})
    deriv_fields = ("funding", "open_interest", "liquidations")
    deriv_count = sum(derivatives.get(k) is not None for k in deriv_fields) if isinstance(derivatives, dict) else 0
    deriv_bias = str(derivatives.get("bias", "")).lower() if isinstance(derivatives, dict) else ""
    points["مشتقات/احساسات"] = 10 if deriv_count == 3 and deriv_bias in bias[setup["direction"]] else 5 if deriv_count >= 2 and deriv_bias in {"neutral", "خنثی"} else 0
    macro = p.get("macro", {})
    macro_fields = ("dxy", "rates", "equities", "btc_dominance")
    macro_count = sum(macro.get(k) is not None for k in macro_fields) if isinstance(macro, dict) else 0
    macro_bias = str(macro.get("bias", "")).lower() if isinstance(macro, dict) else ""
    points["ماکرو"] = 10 if macro_count == 4 and macro_bias in bias[setup["direction"]] else 5 if macro_count >= 2 and macro_bias in {"neutral", "خنثی"} else 0
    points["ریسک‌به‌ریوارد"] = 15 if rr[0] >= 1.5 and rr[1] >= 2 else min(14, max(0, int(rr[1] / 2 * 14)))
    timing = p["timing"]
    session = str(timing["session"])
    points["زمان/خبر"] = 10 if not timing["weekend"] and not timing["high_impact_news_within_hours"] and session in ("london", "new_york", "overlap") else 4
    score = sum(points.values())
    stop_structural = stop < sup and sup - stop >= .5 * atr if buy else stop > res and stop - res >= .5 * atr
    buffer_ok = .5 * atr <= distance <= 1.5 * atr
    best_rr = rr[1]
    prob = setup["win_probability"] / 100
    ev = prob * best_rr - (1 - prob)
    blockers = []
    if timing["high_impact_news_within_hours"]: blockers.append("خبر پرریسک نزدیک است")
    if timing["weekend"]: blockers.append("آخر هفته/نقدشوندگی کم")
    if not stop_structural: blockers.append("حدضرر پشت ساختار نیست یا بافر ۰٫۵ ATR ندارد")
    if not buffer_ok: blockers.append("فاصلهٔ حدضرر بیرون از ۰٫۵ تا ۱٫۵ ATR است")
    if rr[0] < 1.5 or best_rr < 2: blockers.append("RR کمتر از حداقل لازم است")
    if ev <= 0: blockers.append("EV غیرمثبت است")
    if mult is None: blockers.append("ضریب ارزش قرارداد موجود نیست؛ حجم نامشخص است")
    if score < 70: blockers.append("امتیاز همگرایی کمتر از ۷۰ است")
    action = setup["direction"] if not blockers else "NO_TRADE"
    prob_pct = int(setup["win_probability"])
    missing = []
    if not all(k in ind for k in ("ema_fast", "ema_slow", "rsi", "macd", "macd_signal")): missing.append("اندیکاتورها")
    if deriv_count < 3 or not deriv_bias: missing.append("فاندینگ/OI/لیکوییدیشن یا بایاس")
    if macro_count < 4 or not macro_bias: missing.append("DXY/نرخ‌ها/سهام/دامیننس یا بایاس")
    if mult is None: missing.append("ضریب ارزش قرارداد")
    missing.append("تازگی داده به‌طور مستقل قابل تأیید نیست")
    rr_text = "/".join(_fmt(x) for x in rr)
    sname = {"london": "لندن", "new_york": "نیویورک", "overlap": "همپوشانی لندن/نیویورک"}.get(session, session)
    # سطوح در پلن صریحاً به‌عنوان ورودی کاربر معرفی شده‌اند، نه پیشنهاد ربات.
    lines = [
        f"📊 <b>{html.escape(p['symbol'])} | {html.escape(str(p['timeframe']))} | {html.escape(str(p['style']))}</b>",
        f"<b>۱. حکم:</b> {action} | احتمال ورودی کاربر {prob_pct}% (غیرکالیبره) | امتیاز {score}/100",
        f"<b>۲. ساختار:</b> روزانه {htf}؛ اصلی {main}؛ ورود {ent_struct}. رژیم: {'روند' if 'صعودی' in main or 'نزولی' in main else 'رنج/مختلط'}.",
        f"<b>سطح/نقدینگی:</b> کف/سقف اخیر { _fmt(sup) } / {_fmt(res)}؛ {'ورود نزدیک سطح' if near_level else 'ورود دور از سطح اخیر'}. FVG/OB قطعی قابل استنتاج نیست.",
        f"<b>تأیید:</b> EMA {ind.get('ema_fast','ندارد')}/{ind.get('ema_slow','ندارد')}، RSI {ind.get('rsi','ندارد')}، MACD {ind.get('macd','ندارد')}/{ind.get('macd_signal','ندارد')}، ATR {_fmt(atr)}، حجم نسبی {_fmt(rel_vol) if rel_vol is not None else 'نامشخص'}.",
        f"<b>امتیاز اجزا:</b> ساختار {points['ساختار HTF']}/20؛ ناحیه {points['ناحیه/نقدینگی']}/20؛ مومنتوم/حجم {points['مومنتوم و حجم']}/15؛ مشتقات {points['مشتقات/احساسات']}/10؛ ماکرو {points['ماکرو']}/10؛ RR {points['ریسک‌به‌ریوارد']}/15؛ زمان {points['زمان/خبر']}/10. بایاس مشتقات/ماکرو از ورودی شماست.",
        f"<b>زمان/خبر:</b> {html.escape(sname)}؛ خبر مهم نزدیک {'بله' if timing['high_impact_news_within_hours'] else 'خیر'}؛ آخر هفته {'بله' if timing['weekend'] else 'خیر'}.",
        f"<b>۳. سناریوها:</b> {setup['direction']} {prob_pct}% / مخالف {100-prob_pct}% (مبتنی بر تخمین ارسالی، نه مدل کالیبره).",
        f"<b>۴. پلن ورودی کاربر:</b> ورود {_fmt(entry)}؛ SL {_fmt(stop)}؛ TP {' / '.join(_fmt(x) for x in tps)}؛ RR {rr_text}؛ حجم {_fmt(size) if size is not None else 'نامشخص'}؛ ریسک پولی {_fmt(risk_cash)}.",
        "<b>۵. مدیریت:</b> ۵۰٪ در TP1، سپس SL به سر‌به‌سر؛ باقی با ساختار/ATR تریل. توقف زمانی: اگر طی ۳ کندل ورود تریگر/پیشروی رخ نداد، بازبینی/خروج.",
        f"<b>۶. تریگر:</b> {html.escape(str(setup['trigger'])[:180])}؛ ابطال: بسته‌شدن آن‌سوی {_fmt(stop)}.",
        f"<b>۷. Red Team:</b> {'ساختار تایم‌فریم‌ها با جهت معامله همسو نیست' if not (aligned(htf) and aligned(main)) else 'احتمال برد ورودی شما مستقل کالیبره نشده و می‌تواند EV را بیش‌برآورد کند'}. فیلترهای ردشده: {html.escape(', '.join(blockers) if blockers else 'هیچ‌کدام')}.",
        f"<b>۸. داده‌های ناقص:</b> {', '.join(missing) if missing else 'فیلد اختیاری مهمی جا نیفتاده است'}.",
    ]
    result = {"symbol": p["symbol"], "timeframe": p["timeframe"], "action": action,
              "entry": entry if action != "NO_TRADE" else 0, "stop_loss": stop if action != "NO_TRADE" else 0,
              "take_profits": tps if action != "NO_TRADE" else [], "risk_reward": round(best_rr, 4) if action != "NO_TRADE" else 0,
              "position_size": round(size, 8) if action != "NO_TRADE" and size is not None else 0,
              "confidence": prob_pct, "score": score,
              "invalidation": str(setup.get("invalidation") or f"بسته‌شدن قیمت آن‌سوی {_fmt(stop)}")[:200]}
    report = "\n\n".join(lines) + "\n\n<pre>" + html.escape(json.dumps(result, ensure_ascii=False)) + "</pre>"
    context = {
        "daily_structure": htf, "main_structure": main, "entry_structure": ent_struct,
        "entry_near_recent_level": near_level, "ema_aligned": bool(ema_ok),
        "rsi_in_directional_band": bool(rsi_ok), "macd_aligned": bool(macd_ok),
        "relative_volume_at_least_one": bool(rel_vol is not None and rel_vol >= 1),
        "stop_outside_recent_structure_with_buffer": bool(stop_structural),
        "stop_distance_in_atr": round(distance / atr, 3),
        "weekend": timing["weekend"],
        "high_impact_news_within_hours": timing["high_impact_news_within_hours"],
    }
    return report, {"score": score, "action": action, "components": points, "rr": rr,
                    "ev": ev, "hard_reasons": blockers, "context": context}


def schema_text() -> str:
    template = {
        "symbol": "نماد", "timeframe": "4h", "entry_timeframe": "1h", "style": "intraday",
        "balance": 1000, "risk_pct": 0.5, "point_value_per_unit": 1,
        "candles": {"1d": "اینجا آرایهٔ ۲۰+ کندل", "4h": "اینجا آرایهٔ ۲۰+ کندل", "1h": "اینجا آرایهٔ ۲۰+ کندل"},
        "indicators": {"atr": 1, "ema_fast": 1, "ema_slow": 1, "rsi": 50, "macd": 0, "macd_signal": 0, "relative_volume": 1},
        "derivatives": {"funding": 0, "open_interest": 0, "liquidations": 0, "bias": "neutral"},
        "macro": {"dxy": "...", "rates": "...", "equities": "...", "btc_dominance": "...", "bias": "neutral"},
        "timing": {"session": "london", "weekend": False, "high_impact_news_within_hours": False},
        "setup": {"direction": "BUY", "entry": 100, "stop_loss": 99, "take_profits": [102, 103], "win_probability": 55, "trigger": "تریگر تأیید"},
    }
    return ("📈 <b>تحلیل پلن معاملاتی</b>\n\nقیمت و خبر بیرونی دریافت نمی‌کنم. قالب زیر را تکمیل و JSON را بفرست؛ "
            "برای هر تایم‌فریم ۲۰+ کندل با کلیدهای time (ISO-8601 دارای timezone)، open/high/low/close/volume لازم است؛ ترتیب از قدیمی به جدید باشد. متن‌های داخل candles را با آرایهٔ واقعی جایگزین کن؛ اگر متن طولانی است، فایل .json بفرست.\n\n"
            "سطوح setup و احتمال برد ورودی شما هستند، نه پیش‌بینی ربات. احتمال به درصد و حداکثر ۷۰ باشد. "
            "point_value_per_unit ارزش پولی تغییر یک واحد قیمت به‌ازای یک واحد پوزیشن است؛ برای فارکس/قراردادها از مشخصات بروکر بگیر.\n\n"
            f"<pre>{json.dumps(template, ensure_ascii=False, separators=(',', ':'))}</pre>\n"
            "اعداد صرفاً نمونهٔ قالب‌اند، نه سیگنال. لغو: /trade_cancel")
