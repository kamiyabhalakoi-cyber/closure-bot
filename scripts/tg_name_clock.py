# -*- coding: utf-8 -*-
"""🕘 ساعت تهران کنار اسم اکانت دوم — به‌روزرسانی خودکار هر دقیقه (نام = 🕘 HH:MM)."""
import asyncio
import datetime
from telethon import TelegramClient
from telethon.sessions import StringSession
from telethon.tl.functions.account import UpdateProfileRequest

API_ID = 38536341
API_HASH = "5d2ec5526f6a1812a1c4719bfbcabc47"
SESS = "/home/user/tg_second_session.txt"
FA = "۰۱۲۳۴۵۶۷۸۹"
TEHRAN = datetime.timezone(datetime.timedelta(hours=3, minutes=30))


def tehran_hm() -> str:
    hm = datetime.datetime.now(TEHRAN).strftime("%H:%M")
    return "".join(FA[int(c)] if c.isdigit() else ":" for c in hm)


async def main() -> None:
    client = TelegramClient(StringSession(open(SESS).read()), API_ID, API_HASH,
                            connection_retries=10, retry_delay=5, timeout=100)
    await client.connect()
    print("connected", flush=True)
    while True:
        hm = tehran_hm()
        try:
            await client(UpdateProfileRequest(first_name="🕘 " + hm, last_name="."))
            print("updated", hm, flush=True)
        except Exception as e:
            wait = getattr(e, "seconds", 0)
            print("err", type(e).__name__, e, flush=True)
            if wait:
                await asyncio.sleep(wait + 5)
        now = datetime.datetime.now(TEHRAN)
        await asyncio.sleep(60 - now.second + 1)


if __name__ == "__main__":
    asyncio.run(main())
