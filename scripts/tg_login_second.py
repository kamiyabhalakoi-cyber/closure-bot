# -*- coding: utf-8 -*-
"""ورود به اکانت دوم تلگرام (خط جدید). فاز ۱: درخواست کد — فاز ۲: confirm <code>."""
import sys, json, asyncio
from telethon import TelegramClient
from telethon.sessions import StringSession

API_ID = 38536341
API_HASH = "5d2ec5526f6a1812a1c4719bfbcabc47"
PHONE = "+989100702563"
SESS = "/home/user/tg_second_session.txt"
STATE = "/home/user/.tg_second_state.json"


async def request_code():
    client = TelegramClient(StringSession(), API_ID, API_HASH, connection_retries=5, timeout=100)
    await client.connect()
    sent = await client.send_code_request(PHONE)
    with open(SESS, "w") as f:
        f.write(client.session.save())
    json.dump({"phone": PHONE, "hash": sent.phone_code_hash}, open(STATE, "w"))
    print("CODE_SENT type=", sent.type)
    await client.disconnect()


async def confirm(code):
    st = json.load(open(STATE))
    client = TelegramClient(StringSession(open(SESS).read()), API_ID, API_HASH, connection_retries=5, timeout=100)
    await client.connect()
    try:
        await client.sign_in(phone=st["phone"], code=code, phone_code_hash=st["hash"])
    except Exception as e:
        name = type(e).__name__
        if "SessionPasswordNeeded" in name:
            print("NEED_2FA")
        elif "PhoneNumberUnoccupied" in name:
            print("NEED_SIGNUP")
        elif "PhoneCode" in name:
            print("BAD_CODE", e)
        else:
            print("ERR", name, e)
        await client.disconnect()
        return
    me = await client.get_me()
    with open(SESS, "w") as f:
        f.write(client.session.save())
    print("OK id=", me.id, "user=", me.username, "name=", me.first_name)
    await client.disconnect()


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "confirm":
        asyncio.run(confirm(sys.argv[2]))
    else:
        asyncio.run(request_code())
