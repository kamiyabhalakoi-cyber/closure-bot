"""اپ اصلی ربات (aiogram 3): دستورات ادمین، حالت REVIEW، مدیریت گروه،
health check و گزارش آماری روزانه.
اجرا: python -m teknews.bot_app
"""
from __future__ import annotations

import asyncio
import datetime
import os

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import (CallbackQuery, Message, InlineKeyboardButton,
                           InlineKeyboardMarkup)

from .human import GroupManager, HumanRhythm, TEHRAN
from .infra import log

ADMIN_IDS = {int(x) for x in os.environ.get("ADMIN_IDS", "0").split(",") if x}

dp = Dispatcher()
PAUSED = False


def is_admin(m: Message) -> bool:
    return m.from_user is not None and m.from_user.id in ADMIN_IDS


@dp.message(Command("pause"))
async def cmd_pause(m: Message):
    global PAUSED
    if is_admin(m):
        PAUSED = True
        await m.reply("⏸ انتشار متوقف شد.")


@dp.message(Command("resume"))
async def cmd_resume(m: Message):
    global PAUSED
    if is_admin(m):
        PAUSED = False
        await m.reply("▶️ انتشار ادامه دارد.")


@dp.message(Command("status"))
async def cmd_status(m: Message):
    if is_admin(m):
        await m.reply(f"⚙️ وضعیت: {'⏸ paused' if PAUSED else '▶️ running'} | "
                      f"حالت: {os.environ.get('MODE', 'AUTO')}")


@dp.message(Command("stats"))
async def cmd_stats(m: Message):
    if not is_admin(m):
        return
    from .infra import RedisQueue
    q = RedisQueue(os.environ.get("REDIS_URL", "redis://localhost:6379/0"), "stats")
    r = await q._client()
    today = datetime.datetime.now(TEHRAN).strftime("%Y-%m-%d")
    n = await r.get(f"stats:posts:{today}") or 0
    await m.reply(f"📊 امروز: {n} پست منتشرشده")


@dp.callback_query(F.data.startswith("review:"))
async def cb_review(c: CallbackQuery):
    if c.from_user.id not in ADMIN_IDS:
        return
    _, verdict, _cid = c.data.split(":")
    if verdict == "ok":
        from .publish import build_caption, pop_pending
        job = pop_pending(_cid)
        if job:
            target = os.environ.get("TARGET_CHAT", "@teknews_farsi")
            await c.bot.send_message(target, build_caption(job),
                                     parse_mode="HTML",
                                     disable_web_page_preview=True)
            await c.message.edit_caption(
                caption=c.message.caption + "\n\n✅ تأیید و منتشر شد")
        else:
            await c.message.edit_caption(
                caption=c.message.caption + "\n\n✅ تأیید شد")
    else:
        await c.message.edit_caption(caption=c.message.caption + "\n\n❌ رد شد")
    await c.answer()


@dp.message(F.new_chat_members)
async def on_join(m: Message):
    gm: GroupManager = dp["group_manager"]
    await m.answer(gm.welcome_text())


@dp.message(F.text)
async def on_text(m: Message):
    gm: GroupManager = dp["group_manager"]
    reply = await gm.on_message(m)
    if reply:
        await m.reply(reply[:500])


async def daily_report_loop(bot: Bot):
    """گزارش آماری روزانه به ادمین."""
    while True:
        now = datetime.datetime.now(TEHRAN)
        target = now.replace(hour=21, minute=0, second=0)
        if target <= now:
            target += datetime.timedelta(days=1)
        await asyncio.sleep((target - now).total_seconds())
        for admin in ADMIN_IDS:
            try:
                await bot.send_message(admin, "📋 گزارش روزانهٔ تک‌نیوز: سیستم فعال است ✅")
            except Exception:
                pass


async def healthcheck():
    """health check ساده روی پورت 8080."""
    from aiohttp import web

    async def ok(_):
        return web.Response(text="ok")
    app = web.Application()
    app.router.add_get("/healthz", ok)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", 8080).start()


async def main():
    from .human import GroupManager
    from .infra import LLMClient

    llm = LLMClient(
        os.environ.get("LLM_API_BASE", ""), os.environ.get("LLM_API_KEY", ""),
        os.environ.get("LLM_STRONG_MODEL", ""), os.environ.get("LLM_SMALL_MODEL", ""),
        os.environ.get("EMBEDDING_MODEL", ""))

    bot = Bot(token=os.environ["TELEGRAM_BOT_TOKEN"])
    dp["group_manager"] = GroupManager(llm=llm)
    await healthcheck()
    log.info("bot app up")
    await asyncio.gather(dp.start_polling(bot), daily_report_loop(bot))


if __name__ == "__main__":
    asyncio.run(main())
