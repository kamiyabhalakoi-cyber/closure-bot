"""نقطهٔ شروع برنامه: ربات + پایش وب + مانیتور کانال‌ها، همه در یک پروسه."""
from __future__ import annotations

import asyncio
import logging
import os
import signal
from pathlib import Path

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode

from . import tg_watcher, tme_watcher, web_watcher
from .digest import digest_loop
from .bot import COMMANDS, setup_handlers
from .config import Config
from .db import Database
from .pipeline import NewsPipeline

log = logging.getLogger("app")


def start_health_server() -> None:
    """سرور کوچک سلامت (GET / و /health) برای پلتفرم‌هایی مثل Render.

    هم تأیید سلامت را پاس می‌دهد، هم با پینگ‌های دوره‌ای سرویس را بیدار نگه می‌دارد.
    پورت از متغیر PORT خوانده می‌شود (Render خودش تعیین می‌کند؛ پیش‌فرض 10000).
    """
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    port = int(os.environ.get("PORT", "10000"))

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            body = b"ok"
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):  # لاگ شلوغ نکن
            pass

    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    log.info("health server listening on 0.0.0.0:%s (/health)", port)


async def supervise(name: str, factory) -> None:
    """اجرای دائمی یک سرویس؛ در صورت خطا/توقف دوباره بالا می‌آید."""
    while True:
        try:
            log.info("[%s] started", name)
            await factory()
            log.warning("[%s] exited; restarting in 30s", name)
            await asyncio.sleep(30)
        except asyncio.CancelledError:
            log.info("[%s] cancelled", name)
            raise
        except Exception:  # noqa: BLE001
            log.exception("[%s] crashed; restarting in 15s", name)
            await asyncio.sleep(15)


async def main() -> None:
    cfg = Config.load()
    logging.basicConfig(
        level=getattr(logging, cfg.log_level, logging.INFO),
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
    )

    # اطمینان از وجود پوشهٔ داده‌ها
    Path(cfg.database_path).parent.mkdir(parents=True, exist_ok=True)
    Path(cfg.tg_session).parent.mkdir(parents=True, exist_ok=True)

    # سرور سلامت (برای Render و پینگ‌های بیدارساز)
    start_health_server()

    db = Database(cfg.database_path)
    await db.init()

    bot = Bot(cfg.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    pipeline = NewsPipeline(bot, db, broadcast_on_first=cfg.broadcast_on_first_run,
                            channel=cfg.news_channel)

    dp = Dispatcher()
    setup_handlers(dp)
    await bot.set_my_commands(COMMANDS)
    log.info("bot polling starting…")

    extra_channels = await db.list_channels()
    tasks = [
        asyncio.create_task(supervise(
            "bot", lambda: dp.start_polling(bot, handle_signals=False, db=db,
                                            pipeline=pipeline, admin_ids=cfg.admin_ids)),
            name="bot"),
        asyncio.create_task(supervise(
            "web", lambda: web_watcher.run(pipeline, cfg)), name="web"),
        asyncio.create_task(supervise(
            "tme", lambda: tme_watcher.run(pipeline, cfg, extra_channels)),
            name="tme"),
        asyncio.create_task(supervise(
            "digest", lambda: digest_loop(bot, db)), name="digest"),
    ]
    if cfg.api_id and cfg.api_hash:
        tasks.append(asyncio.create_task(supervise(
            "tg", lambda: tg_watcher.run(pipeline, cfg, extra_channels)), name="tg"))
    else:
        log.warning("API_ID/API_HASH تنظیم نشده؛ مانیتور کانال‌های تلگرامی غیرفعال است "
                    "(فقط پایش وب فعال می‌ماند)")

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)

    await stop.wait()
    log.info("shutting down…")
    for t in tasks:
        t.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    await bot.session.close()
    await db.close()
    log.info("bye 👋")


if __name__ == "__main__":
    asyncio.run(main())
