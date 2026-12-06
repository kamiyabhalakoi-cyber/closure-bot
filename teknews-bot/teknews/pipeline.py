"""سیم‌کشی موتورها: جمع‌آوری ← پالایش ← ارزیابی ← تایتل ← ترجمه ← انتشار.
اجرا: python -m teknews.pipeline
"""
from __future__ import annotations

import asyncio
import os
from pathlib import Path


def _load_env():
    """خواندن .env اگر متغیرها ست نشده باشند."""
    p = Path(__file__).resolve().parent.parent / ".env"
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, _, v = line.partition("=")
                os.environ.setdefault(k.strip(), v.strip())


from .collector import Collector, load_sources
from .dedup import Deduplicator
from .verify import Verifier
from .titles import TitleEngine, load_style
from .localize import LocalizeEngine
from .publish import Publisher
from .human import HumanRhythm
from .infra import (DbWriter, LLMClient, RedisQueue, SupabaseRestWriter,
                    log, make_engine, init_db)


async def build_vector_search(engine, max_distance: float = 0.60):
    """جست‌وجوی cosine در pgvector — نزدیک‌ترین همسایه با تیتر و بردار (برای is_near_dup)."""
    try:
        import json
        from sqlalchemy import select, text
        from sqlalchemy.ext.asyncio import async_sessionmaker

        Session = async_sessionmaker(engine)

        async def search(vec: list):
            async with Session() as s:
                sql = text(
                    "SELECT id, lead_title, embedding::text FROM clusters "
                    "WHERE (embedding <=> :v) <= :maxd "
                    "ORDER BY embedding <=> :v LIMIT 1")
                # دامنهٔ گشاد (0.60 ≈ کف کد 0.40) — قضاوت نهایی با is_near_dup ترکیبی
                row = (await s.execute(sql, {"v": str(vec),
                                             "maxd": max_distance})).first()
                if not row:
                    return None
                try:
                    hvec = json.loads(row[2]) if row[2] else None
                except Exception:
                    hvec = None
                return (row[0], row[1] or "", hvec)
        return search
    except Exception as e:
        log.warning(f"pgvector search unavailable: {e}")
        return None


async def main():
    _load_env()
    redis_url = os.environ.get("REDIS_URL", "")
    mode = os.environ.get("MODE", "AUTO")

    # بدون Redis ← صف‌های درون‌حافظه (اجرای مستقل)
    from .infra import MemoryQueue
    QueueCls = RedisQueue if redis_url else MemoryQueue

    llm = LLMClient(
        api_base=os.environ.get("LLM_API_BASE", "https://api.openai.com/v1"),
        api_key=os.environ.get("LLM_API_KEY", ""),
        strong_model=os.environ.get("LLM_STRONG_MODEL", "gpt-4o-mini"),
        small_model=os.environ.get("LLM_SMALL_MODEL", "gpt-4o-mini"),
        embedding_model=os.environ.get("EMBEDDING_MODEL", "text-embedding-3-small"))

    q_raw = QueueCls(redis_url, "q:raw")
    q_clusters = QueueCls(redis_url, "q:clusters")
    q_scored = QueueCls(redis_url, "q:scored")
    q_titled = QueueCls(redis_url, "q:titled")
    q_localized = QueueCls(redis_url, "q:localized")
    q_publish = QueueCls(redis_url, "q:publish")

    engine = None
    db_writer = None
    database_url = os.environ.get("DATABASE_URL", "").strip()
    db_transport = os.environ.get("DB_TRANSPORT", "postgres").strip().lower()
    supabase_url = os.environ.get("SUPABASE_URL", "").strip()
    # Prefer the modern sb_secret_ key; retain the legacy JWT name during migration.
    supabase_key = (os.environ.get("SUPABASE_SECRET_KEY", "").strip()
                    or os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip())
    if database_url and db_transport != "rest":
        engine = make_engine(database_url)
        await init_db(engine)
        vsearch = await build_vector_search(
                     engine, max_distance=float(os.environ.get("DEDUP_DB_MAX_DISTANCE", "0.60")))
        db_writer = DbWriter(engine)
    elif supabase_url and supabase_key:
        # Daytona permits HTTPS to Supabase but drops outbound Postgres TCP.
        db_writer = SupabaseRestWriter(supabase_url, supabase_key)
        vsearch = None
    else:
        vsearch = None

    collector = Collector(load_sources(), q_raw)
    dedup = Deduplicator(q_raw, q_clusters, llm=llm, vector_search=vsearch,
                         similarity=float(os.environ.get("DEDUP_SIMILARITY", "0.56")))
    if db_writer:
        collector.db = db_writer
        dedup.db = db_writer
    verify = Verifier(q_clusters, q_scored)
    titles = TitleEngine(q_scored, q_titled, llm=llm, style=load_style())
    localize = LocalizeEngine(q_titled, q_localized, llm=llm)

    from aiogram import Bot
    bot = Bot(token=os.environ["TELEGRAM_BOT_TOKEN"])
    publisher = Publisher(
        bot, target_chat=os.environ.get("TARGET_CHAT", "@teknews_farsi"),
        admin_ids=[int(x) for x in os.environ.get("ADMIN_IDS", "0").split(",") if x],
        mode=mode)
    rhythm = HumanRhythm()

    async def publish_loop():
        import json as _json
        import time as _time
        from .infra import get_upstash
        from .pure import next_gap_minutes
        recent_titles: dict = {}
        up_init = get_upstash()
        if up_init is not None:
            saved_raw = await up_init.get("teknews:ready_posts")
            if saved_raw:
                try:
                    for item in (_json.loads(saved_raw) or [])[:10]:
                        await q_localized.push(item)
                except Exception:
                    pass

        async def _persist_ready(current_msg=None):
            up = get_upstash()
            if up is None:
                return
            pending = ([current_msg] if current_msg else []) + list(getattr(q_localized, "_items", []))
            # حذف embedding سنگین قبل از ذخیره در کش آماده
            slim = [{k: v for k, v in m.items() if k != "embedding"} for m in pending[:8]]
            await up.setex("teknews:ready_posts", 21600, _json.dumps(slim, ensure_ascii=False))

        while True:
            msg = await q_localized.pop(timeout=5)   # ← مصرف‌کنندهٔ q:localized
            if msg is None:
                continue
            ttl = (msg.get("post_title") or "").strip()
            now = _time.time()
            recent_titles = {k: v for k, v in recent_titles.items()
                             if now - v < 86400}
            import difflib as _difflib
            near_dup = ttl and any(
                _difflib.SequenceMatcher(None, ttl, k).ratio() >= 0.8
                for k in recent_titles)
            if ttl and (near_dup or ttl in recent_titles or
                        (db_writer and await db_writer.title_recent(ttl))):
                log.warning(f"publish skip: duplicate title «{ttl[:40]}»")
                await _persist_ready(None)
                continue

            is_breaking = bool(msg.get("breaking"))
            # ۱) رعایت ساعات سکوت شبانه (حتی در شروع اجرای جدید — مگر خبر فوری)
            if not is_breaking and rhythm.is_quiet_now():
                await _persist_ready(msg)
                await rhythm.wait_turn(breaking=False)

            # ۲) رعایت فاصلهٔ انتشار بین اجراهای متوالی (Upstash + Supabase)
            if not is_breaking:
                wait_sec = 0.0
                up = get_upstash()
                if up is not None:
                    ts_str = await up.get("teknews:next_pub_ts")
                    if ts_str:
                        try:
                            wait_sec = max(wait_sec, float(ts_str) - _time.time())
                        except Exception:
                            pass
                if db_writer and hasattr(db_writer, "last_post_age_minutes"):
                    age_m = await db_writer.last_post_age_minutes()
                    if age_m is not None and age_m < rhythm.lo:
                        wait_sec = max(wait_sec, (rhythm.lo - age_m) * 60.0)
                if wait_sec > 0:
                    await _persist_ready(msg)
                    log.info(f"publish cooldown: waiting {int(wait_sec)}s for human rhythm")
                    await asyncio.sleep(wait_sec)

            try:
                sent = await publisher.handle(msg)
                if db_writer and sent is not None:
                    await db_writer.save_post(msg, getattr(sent, "message_id", None))
                if sent is not None:
                    now = _time.time()
                    if ttl:
                        recent_titles[ttl] = now
                    gap_m = next_gap_minutes(rhythm.rng, rhythm.lo, rhythm.hi, rhythm.mode)
                    up = get_upstash()
                    if up is not None:
                        await up.setex("teknews:next_pub_ts", int(gap_m * 60),
                                       str(round(now + gap_m * 60, 1)))
                    await _persist_ready(None)
                log.info(f"published {msg.get('cluster_id')} -> {bool(sent)}")
            except Exception as e:
                log.error(f"publish fail: {e}")

    log.info("pipeline up — engines ①→⑦ live")
    tasks = [
        collector.run(), dedup.run(), verify.run(), titles.run(),
        localize.run(), publish_loop()
    ]
    import sys as _sys
    dur = 0
    if "--duration" in _sys.argv:
        try:
            dur = int(_sys.argv[_sys.argv.index("--duration") + 1])
        except Exception:
            dur = 0
    if dur > 0:
        try:
            await asyncio.wait_for(asyncio.gather(*tasks), timeout=dur)
        except asyncio.TimeoutError:
            log.info(f"pipeline window completed ({dur}s)")
    else:
        await asyncio.gather(*tasks)
    await bot.session.close()
    if engine is not None:
        await engine.dispose()
    if db_writer is not None and hasattr(db_writer, "close"):
        await db_writer.close()


if __name__ == "__main__":
    asyncio.run(main())
