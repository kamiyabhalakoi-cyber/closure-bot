"""یادآوری شخصی — منطق خالص (تست‌پذیر)."""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

TEHRAN = ZoneInfo("Asia/Tehran")

_TIME_RE = re.compile(r"(?:ساعت\s*)?(\d{1,2})(?::(\d{2}))?")


def parse_reminder(text: str, now: datetime | None = None) -> dict | None:
    """/remind 07:30 متن یادآوری → {'at': iso, 'text': ...}

    ساعت: «07:30» یا «7» یا «ساعت ۷» — باقی متن، یادآوری است.
    زمان اجرا: نزدیک‌ترین occurrence آن ساعت (امروز اگر جلوتر، وگرنه فردا).
    ارقام فارسی پذیرفته می‌شود.
    """
    if not text or not text.strip():
        return None
    fa = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
    t = text.translate(fa).strip()
    m = _TIME_RE.search(t)
    if not m:
        return None
    hh = int(m.group(1))
    mm = int(m.group(2) or 0)
    if not (0 <= hh <= 23 and 0 <= mm <= 59):
        return None
    content = (t[: m.start()] + t[m.end():]).strip(" ،,-:") or "یادآوری"
    now = now or datetime.now(TEHRAN)
    if now.tzinfo is None:
        now = now.replace(tzinfo=TEHRAN)
    fire = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
    if fire <= now:
        fire += timedelta(days=1)
    return {"at": fire.isoformat(), "text": content}


def is_due(reminder: dict, now: datetime | None = None) -> bool:
    now = now or datetime.now(TEHRAN)
    try:
        at = datetime.fromisoformat(reminder["at"])
    except Exception:  # noqa: BLE001
        return False
    return at <= now


def serialize(reminders: list[dict]) -> str:
    return json.dumps(reminders, ensure_ascii=False)


def deserialize(raw: str | None) -> list[dict]:
    if not raw:
        return []
    try:
        out = json.loads(raw)
        return out if isinstance(out, list) else []
    except Exception:  # noqa: BLE001
        return []
