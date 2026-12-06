# -*- coding: utf-8 -*-
"""🕘 پروفایل زندهٔ اکانت اصلی — فقط با کد:
اسم «ماهان جون» + ساعت تهران (هر دقیقه) + بیوی آمار زندهٔ کانال + آواتار روز/شب + همیشه آنلاین.
در GitHub Actions با --duration 240 اجرا می‌شود.
"""
import asyncio
import datetime
import os
import sys
from pathlib import Path

from telethon import TelegramClient
from telethon.sessions import StringSession
from telethon.tl.functions.account import UpdateProfileRequest, UpdateStatusRequest
from telethon.tl.functions.photos import UploadProfilePhotoRequest
from telethon.tl.functions.channels import GetFullChannelRequest

API_ID = int(os.environ.get("API_ID", "38536341") or 38536341)
API_HASH = os.environ.get("API_HASH", "5d2ec5526f6a1812a1c4719bfbcabc47").strip()
PROFILE_HOME = Path(os.environ.get("TG_PROFILE_HOME", "/home/user"))
SESS = PROFILE_HOME / "tg_second_session.txt"
TEHRAN = datetime.timezone(datetime.timedelta(hours=3, minutes=30))

NAME_FANCY = "𝓜𝓪𝓱𝓪𝓷"
BOLD_DIGITS = str.maketrans("0123456789", "𝟎𝟏𝟐𝟑𝟒𝟓𝟔𝟕𝟖𝟗")
AVATAR_DAY = PROFILE_HOME / "content" / "avatar.jpg"
AVATAR_NIGHT = PROFILE_HOME / "content" / "avatar_night.jpg"
AVATAR_STATE = PROFILE_HOME / ".avatar_mode"
AVATAR_REDIS_KEY = "teknews:tg_name_clock:avatar_mode"
_AVATAR_MODE_CACHE = None
CHANNEL = "akhbare_tatili_iran_news"


def tehran_hm() -> str:
    return datetime.datetime.now(TEHRAN).strftime("%H:%M").translate(BOLD_DIGITS)


def display_name() -> str:
    return NAME_FANCY + " 🕘 " + tehran_hm()


def fa_num(n: int) -> str:
    return str(n).translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))


def load_session() -> str:
    s = os.environ.get("TG_USER_SESSION", "").strip()
    return s or open(SESS).read().strip()


async def _upstash_avatar_cmd(args: list):
    """Persistent avatar mode between ephemeral GitHub Actions runners."""
    url = os.environ.get("UPSTASH_REDIS_REST_URL", "").strip().rstrip("/")
    token = os.environ.get("UPSTASH_REDIS_REST_TOKEN", "").strip()
    if not url or not token:
        return None, False
    try:
        import httpx
        async with httpx.AsyncClient(timeout=8) as client:
            response = await client.post(
                url, headers={"Authorization": f"Bearer {token}"}, json=args)
            response.raise_for_status()
            body = response.json()
            if isinstance(body, dict) and "error" not in body:
                return body.get("result"), True
    except Exception:
        pass
    return None, False


async def sync_avatar(client) -> str:
    """روز (۸-۲۰) / شب (۲۰-۸)؛ حالت در Upstash بین اجراهای کوتاه Actions می‌ماند."""
    global _AVATAR_MODE_CACHE
    hour = datetime.datetime.now(TEHRAN).hour
    mode = "day" if 8 <= hour < 20 else "night"
    if mode == _AVATAR_MODE_CACHE:
        return mode

    prev, ok = await _upstash_avatar_cmd(["GET", AVATAR_REDIS_KEY])
    if not ok or not isinstance(prev, str):
        try:
            prev = AVATAR_STATE.read_text(encoding="utf-8").strip()
        except Exception:
            prev = ""

    if mode != prev:
        path = AVATAR_DAY if mode == "day" else AVATAR_NIGHT
        if not path.is_file():
            raise FileNotFoundError(str(path))
        await client(UploadProfilePhotoRequest(file=await client.upload_file(str(path))))
        print("avatar-uploaded", mode, flush=True)
        _, stored = await _upstash_avatar_cmd(
            ["SET", AVATAR_REDIS_KEY, mode, "EX", 172800])
        if not stored:
            PROFILE_HOME.mkdir(parents=True, exist_ok=True)
            AVATAR_STATE.write_text(mode, encoding="utf-8")

    _AVATAR_MODE_CACHE = mode
    return mode


async def main() -> None:
    duration = 0
    if "--duration" in sys.argv:
        duration = int(sys.argv[sys.argv.index("--duration") + 1])
    client = TelegramClient(StringSession(load_session()), API_ID, API_HASH,
                            connection_retries=10, retry_delay=5, timeout=100)
    await client.connect()
    print("connected", flush=True)
    started = datetime.datetime.now()
    members = None
    while True:
        try:
            await client(UpdateStatusRequest(offline=False))  # همیشه آنلاین
        except Exception as e:
            print("online-err", type(e).__name__, flush=True)
        try:
            if members is None or datetime.datetime.now().minute % 10 == 0:
                full = await client(GetFullChannelRequest(CHANNEL))
                members = full.full_chat.participants_count
        except Exception:
            pass
        about = "🤖 ربات و اتوماسیون | 📢 @akhbare_tatili_iran_news"
        if members is not None:
            about += " | 👥 " + fa_num(members)
        try:
            await client(UpdateProfileRequest(first_name=display_name(), last_name="", about=about))
            print("updated", tehran_hm(), "members:", members, flush=True)
        except Exception as e:
            wait = getattr(e, "seconds", 0)
            print("err", type(e).__name__, e, flush=True)
            if wait:
                await asyncio.sleep(wait + 5)
        try:
            mode = await sync_avatar(client)
            print("avatar:", mode, flush=True)
        except Exception as e:
            print("avatar-err", type(e).__name__, flush=True)
        now = datetime.datetime.now(TEHRAN)
        await asyncio.sleep(60 - now.second + 1)
        if duration and (datetime.datetime.now() - started).total_seconds() >= duration:
            print("window done", flush=True)
            break
    await client.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
