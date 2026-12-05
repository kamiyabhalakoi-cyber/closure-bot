# -*- coding: utf-8 -*-
"""🕘 ساعت تهران کنار اسم اکانت دوم — به‌روزرسانی خودکار هر دقیقه (نام = 🕘 HH:MM).

در محیط GitHub Actions با --duration 280 اجرا می‌شود (پنجرهٔ ۵ دقیقه‌ای هر اجرا).
سشن از متغیر TG_USER_SESSION (یا فایل tg_second_session.txt) خوانده می‌شود.
"""
import asyncio
import datetime
import os
import sys

from telethon import TelegramClient
from telethon.sessions import StringSession
from telethon.tl.functions.account import UpdateProfileRequest

API_ID = int(os.environ.get("API_ID", "38536341") or 38536341)
API_HASH = os.environ.get("API_HASH", "5d2ec5526f6a1812a1c4719bfbcabc47").strip()
SESS = "/home/user/tg_second_session.txt"
FA = "۰۱۲۳۴۵۶۷۸۹"
TEHRAN = datetime.timezone(datetime.timedelta(hours=3, minutes=30))

# ✨ استایل اسم و ساعت: 𝓜𝓪𝓱𝓪𝓷 (بلد-اسکریپت) + اعداد بلد
NAME_FANCY = "ماهان جون"
BOLD_DIGITS = str.maketrans("0123456789", "𝟎𝟏𝟐𝟑𝟒𝟓𝟔𝟕𝟖𝟗")


def tehran_hm() -> str:
    hm = datetime.datetime.now(TEHRAN).strftime("%H:%M")
    return hm.translate(BOLD_DIGITS)


def display_name() -> str:
    return NAME_FANCY + " 🕘 " + tehran_hm()


def load_session() -> str:
    s = os.environ.get("TG_USER_SESSION", "").strip()
    return s or open(SESS).read().strip()


async def main() -> None:
    duration = 0
    if "--duration" in sys.argv:
        duration = int(sys.argv[sys.argv.index("--duration") + 1])
    client = TelegramClient(StringSession(load_session()), API_ID, API_HASH,
                            connection_retries=10, retry_delay=5, timeout=100)
    await client.connect()
    print("connected", flush=True)
    started = datetime.datetime.now()
    while True:
        hm = tehran_hm()
        try:
            await client(UpdateProfileRequest(first_name=display_name(), last_name=""))
            print("updated", hm, flush=True)
        except Exception as e:
            wait = getattr(e, "seconds", 0)
            print("err", type(e).__name__, e, flush=True)
            if wait:
                await asyncio.sleep(wait + 5)
        now = datetime.datetime.now(TEHRAN)
        await asyncio.sleep(60 - now.second + 1)
        if duration and (datetime.datetime.now() - started).total_seconds() >= duration:
            print("window done", flush=True)
            break
    await client.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
