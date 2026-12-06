# -*- coding: utf-8 -*-
"""سقف‌بودجهٔ سرویس‌های API — شمارش مصرف و قطع قبل از اتمام سهمیه.

پیاده‌سازی: یک فایل کوچک در data/ با «کلید دوره + شمارنده»؛ خطا در شمارش هرگز
سرویس را قطع نمی‌کند (failsafe: اجازه می‌دهد).
"""
from __future__ import annotations

import datetime
from pathlib import Path

_DIR = Path(__file__).resolve().parent.parent / "data"


def _period_key(period: str) -> str:
    now = datetime.datetime.now()
    return now.strftime("%Y-%m") if period == "month" else now.strftime("%Y-%m-%d")


def spend(name: str, limit: int, period: str = "day", n: int = 1) -> bool:
    """True اگر مصرف مجاز است (و ثبت شد)؛ False اگر سقف دوره تمام شده."""
    try:
        _DIR.mkdir(parents=True, exist_ok=True)
        f = _DIR / f"budget_{name}.txt"
        key = _period_key(period)
        used = 0
        if f.exists():
            parts = f.read_text(encoding="utf-8").strip().split()
            if len(parts) == 2 and parts[0] == key:
                used = int(parts[1])
        if used + n > limit:
            return False
        f.write_text(f"{key} {used + n}", encoding="utf-8")
        return True
    except Exception:
        return True
