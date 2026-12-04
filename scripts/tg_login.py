"""ساخت فایل سشن تلگرام برای مانیتور کانال‌ها.

یک بار روی VPS اجرا کنید، شماره و کد تأیید را وارد کنید؛ فایل سشن ذخیره می‌شود.

    python scripts/tg_login.py
"""
from __future__ import annotations

import asyncio
import getpass
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402


async def main() -> None:
    load_dotenv(ROOT / ".env")
    api_id = os.environ.get("API_ID", "").strip()
    api_hash = os.environ.get("API_HASH", "").strip()
    session = os.environ.get("TG_SESSION", "data/tg")

    if not api_id.isdigit() or not api_hash:
        raise SystemExit("❌ ابتدا API_ID و API_HASH را در فایل .env قرار دهید\n"
                         "   (از https://my.telegram.org بخش API development tools)")

    try:
        from telethon import TelegramClient
    except ImportError:
        raise SystemExit("❌ telethon نصب نشده: pip install telethon")

    session_path = Path(session)
    if not session_path.is_absolute():
        session_path = ROOT / session_path
    session_path.parent.mkdir(parents=True, exist_ok=True)

    client = TelegramClient(str(session_path), int(api_id), api_hash)
    await client.start()  # شماره، کد و در صورت نیاز رمز دوم را می‌پرسد
    me = await client.get_me()
    print(f"✅ سشن ساخته شد: {session_path}.session")
    print(f"   وارد شد به عنوان: {me.first_name} (@{me.username})")
    await client.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
