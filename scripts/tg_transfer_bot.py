# -*- coding: utf-8 -*-
"""انتقال مالکیت ربات @Akhbareetatil_bot از اکانت اول به اکانت دوم از طریق BotFather.
فاز prep: اکانت دوم یک پیام به ربات می‌دهد (پیش‌نیاز).
فاز transfer: اکانت اول با BotFather جریان Transfer Ownership را می‌رود.
"""
import sys, asyncio
from telethon import TelegramClient
from telethon.sessions import StringSession

API_ID = 38536341
API_HASH = "5d2ec5526f6a1812a1c4719bfbcabc47"
S1 = "/home/user/tg_user_session.txt"
S2 = "/home/user/tg_second_session.txt"
BOT = "Akhbareetatil_bot"
NEW_OWNER = "@Mahanjnlaa"


def client(path):
    return TelegramClient(StringSession(open(path).read().strip()), API_ID, API_HASH,
                          connection_retries=5, timeout=100)


async def dump(c, who, n=3):
    await asyncio.sleep(6)
    msgs = await c.get_messages(who, limit=n)
    for m in msgs:
        print("---MSG:", (m.text or "")[:300].replace("\n", " | "))
        if m.buttons:
            for ri, row in enumerate(m.buttons):
                for bi, b in enumerate(row):
                    print(f"  BTN[{ri}][{bi}]: {b.text!r}")
    return msgs


async def prep():
    c = client(S2)
    await c.connect()
    await c.send_message(BOT, "/start")
    print("PREP_SENT /start ->", BOT)
    m = await c.get_messages(BOT, limit=1)
    print("BOT_REPLY:", (m[0].text or "")[:200] if m else "none")
    await c.disconnect()


async def transfer():
    c = client(S1)
    await c.connect()
    bf = await c.get_entity("BotFather")
    await c.send_message(bf, "/mybots")
    msgs = await dump(c, bf, 4)
    # ۱) دکمهٔ انتخاب ربات
    clicked = False
    for m in msgs:
        if m.buttons:
            for row in m.buttons:
                for b in row:
                    if "akhbare" in (b.text or "").lower():
                        await m.click(data=b.data)
                        print("CLICKED bot:", b.text)
                        clicked = True
                        break
                if clicked: break
        if clicked: break
    if not clicked:
        print("NO_BOT_BUTTON — پایان"); await c.disconnect(); return

    msgs = await dump(c, bf, 4)
    # ۲) دکمهٔ Transfer Ownership
    clicked = False
    for m in msgs:
        if m.buttons:
            for row in m.buttons:
                for b in row:
                    if "transfer" in (b.text or "").lower():
                        await m.click(data=b.data)
                        print("CLICKED transfer:", b.text)
                        clicked = True
                        break
                if clicked: break
        if clicked: break
    if not clicked:
        print("NO_TRANSFER_BUTTON — پایان"); await c.disconnect(); return

    msgs = await dump(c, bf, 4)
    # ۳) دکمهٔ Choose recipient (اگر باشد)
    for m in msgs:
        if m.buttons:
            for row in m.buttons:
                for b in row:
                    if "recipient" in (b.text or "").lower() or "choose" in (b.text or "").lower():
                        await m.click(data=b.data)
                        print("CLICKED recipient:", b.text)
                        break
    await asyncio.sleep(4)
    # ۴) ارسال نام کاربری گیرنده
    await c.send_message(bf, NEW_OWNER)
    print("SENT recipient:", NEW_OWNER)
    msgs = await dump(c, bf, 4)
    # ۵) تأیید نهایی
    clicked = False
    for m in msgs:
        if m.buttons:
            for row in m.buttons:
                for b in row:
                    t = (b.text or "").lower()
                    if "yes" in t or "sure" in t or "proceed" in t or "confirm" in t:
                        await m.click(data=b.data)
                        print("CLICKED confirm:", b.text)
                        clicked = True
                        break
                if clicked: break
        if clicked: break
    if not clicked:
        # شاید رمز ۲فا خواسته باشد
        for m in msgs:
            if m.text and ("password" in m.text.lower() or "رمز" in m.text or "two-step" in m.text.lower()):
                await c.send_message(bf, "88Uyuy88")
                print("SENT 2FA password (درخواست شده بود)")
                break
    await dump(c, bf, 3)
    await c.disconnect()


if __name__ == "__main__":
    if sys.argv[1] == "prep":
        asyncio.run(prep())
    else:
        asyncio.run(transfer())
