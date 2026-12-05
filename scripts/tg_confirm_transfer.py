# -*- coding: utf-8 -*-
"""کلیک خودکار دکمهٔ تأیید نهایی انتقال مالکیت ربات (پس از آزادشدن محدودیت ۲۴ ساعتهٔ سشن)."""
import asyncio
from telethon import TelegramClient
from telethon.sessions import StringSession
from telethon.errors.rpcerrorlist import SessionTooFreshError

API_ID = 38536341
API_HASH = "5d2ec5526f6a1812a1c4719bfbcabc47"
S1 = "/home/user/tg_user_session.txt"


async def main():
    c = TelegramClient(StringSession(open(S1).read().strip()), API_ID, API_HASH,
                       connection_retries=8, retry_delay=10, timeout=100)
    await c.connect()
    bf = await c.get_entity("BotFather")
    for attempt in range(8):
        await asyncio.sleep(9300 if attempt == 0 else 300)
        msgs = await c.get_messages(bf, limit=8)
        target = None
        for m in msgs:
            if m.buttons:
                for row in m.buttons:
                    for b in row:
                        if "yes" in (b.text or "").lower() and "proceed" in (b.text or "").lower():
                            target = (m, b)
                            break
                    if target: break
            if target: break
        if not target:
            print("NO_CONFIRM_BUTTON (attempt", attempt, ") — آخرین پیام‌ها:", flush=True)
            for m in msgs[:3]:
                print("  ", (m.text or "")[:120].replace("\n", " "), flush=True)
            continue
        try:
            await target[0].click(data=target[1].data)
            print("CONFIRM_CLICKED", flush=True)
        except SessionTooFreshError as e:
            print("STILL_FRESH wait", e.seconds, flush=True)
            await asyncio.sleep(int(e.seconds) + 60)
            continue
        await asyncio.sleep(8)
        for m in await c.get_messages(bf, limit=3):
            print("RESULT:", (m.text or "")[:300].replace("\n", " | "), flush=True)
        break
    await c.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
