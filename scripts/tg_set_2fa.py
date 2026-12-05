# -*- coding: utf-8 -*-
"""ست‌کردن تأیید دو مرحله‌ای (۲فا) روی اکانت دوم — رمز دقیقاً همان‌طور که کاربر داد."""
import asyncio
from telethon import TelegramClient
from telethon.sessions import StringSession
from telethon.password import compute_hash
from telethon.tl.functions.account import GetPasswordRequest, UpdatePasswordSettingsRequest
from telethon.tl import types

API_ID = 38536341
API_HASH = "5d2ec5526f6a1812a1c4719bfbcabc47"
S2 = "/home/user/tg_second_session.txt"
NEW_PASSWORD = "88uyuy88"  # دقیقاً همان‌طور که کاربر نوشت (حساس به حروف)


async def main():
    c = TelegramClient(StringSession(open(S2).read().strip()), API_ID, API_HASH,
                       connection_retries=5, timeout=100)
    await c.connect()
    pwd = await c(GetPasswordRequest())
    print("has_password_before:", pwd.has_password, flush=True)
    if pwd.has_password:
        print("ALREADY_HAS_2FA — تغییر رمز نیاز به رمز فعلی دارد", flush=True)
        await c.disconnect()
        return
    algo = pwd.new_algo
    print("algo:", type(algo).__name__, flush=True)
    new_hash = compute_hash(algo, NEW_PASSWORD)
    settings = types.PasswordInputSettings(new_algo=algo, new_password_hash=new_hash, hint="88")
    await c(UpdatePasswordSettingsRequest(password=types.InputCheckPasswordEmpty(),
                                          new_settings=settings))
    pwd2 = await c(GetPasswordRequest())
    print("has_password_after:", pwd2.has_password, flush=True)
    print("hint:", pwd2.hint, flush=True)
    await c.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
