"""تنظیمات برنامه (از فایل .env)."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"


@dataclass
class Config:
    bot_token: str
    admin_ids: set[int] = field(default_factory=set)
    api_id: int = 0
    api_hash: str = ""
    tg_session: str = "data/tg"
    tg_user_session: str = ""    # StringSession اکانت دوم (کاربری) برای مانیتور کانال‌ها
    database_path: str = "data/bot.db"
    web_poll_interval: int = 120
    broadcast_on_first_run: bool = False
    log_level: str = "INFO"
    news_channel: str = ""          # نام کاربری کانال رسمی اخبار (مثلاً @akhbaretatil)
    digest_hour: int = 20           # ساعت ارسال خلاصهٔ شامگاهی (به وقت تهران)

    @classmethod
    def load(cls) -> "Config":
        load_dotenv(ROOT / ".env")
        token = os.environ.get("BOT_TOKEN", "").strip()
        if not token or "REPLACE" in token:
            raise SystemExit(
                "❌ توکن ربات تنظیم نشده است. فایل .env را از روی .env.example بسازید و "
                "BOT_TOKEN را از @BotFather بگذارید."
            )
        admins_raw = os.environ.get("ADMIN_IDS", "")
        admins = set()
        for part in admins_raw.replace("،", ",").split(","):
            part = part.strip()
            if part.lstrip("-").isdigit():
                admins.add(int(part))
        api_id_raw = os.environ.get("API_ID", "").strip()

        def _abs(path_str: str) -> str:
            p = Path(path_str)
            return str(p if p.is_absolute() else (ROOT / p))

        return cls(
            bot_token=token,
            admin_ids=admins,
            api_id=int(api_id_raw) if api_id_raw.isdigit() else 0,
            api_hash=os.environ.get("API_HASH", "").strip(),
            tg_session=_abs(os.environ.get("TG_SESSION", "data/tg")),
            tg_user_session=os.environ.get("TG_USER_SESSION", "").strip(),
            database_path=_abs(os.environ.get("DATABASE_PATH", "data/bot.db")),
            web_poll_interval=int(os.environ.get("WEB_POLL_INTERVAL", "120")),
            broadcast_on_first_run=os.environ.get(
                "BROADCAST_ON_FIRST_RUN", "false"
            ).strip().lower() in ("1", "true", "yes"),
            log_level=os.environ.get("LOG_LEVEL", "INFO").strip().upper(),
            news_channel=os.environ.get("NEWS_CHANNEL", "@akhbare_tatili_iran_news").strip(),
            digest_hour=int(os.environ.get("DIGEST_HOUR", "20") or 20),
        )


def load_feeds() -> list[dict]:
    path = CONFIG_DIR / "feeds.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    return data.get("feeds", [])


def load_channels() -> list[str]:
    path = CONFIG_DIR / "channels.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    return [c.lstrip("@") for c in data.get("channels", [])]
