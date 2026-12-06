"""زیرساخت مشترک: صف Redis، دیتابیس PostgreSQL + pgvector، کلاینت LLM و لاگ.
وابستگی‌های سنگین داخل توابع import می‌شوند تا تست‌ها بدون زیرساخت اجرا شوند.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import time
from typing import Optional

# ------------------------------------------------------------------ لاگ ساختاریافته


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": round(time.time(), 3),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def parse_sentry_dsn(dsn: str):
    """استخراج (store_url, auth_header) از رشتهٔ SENTRY_DSN؛ در صورت نامعتبر بودن None."""
    from urllib.parse import urlparse
    try:
        p = urlparse((dsn or "").strip().strip('"'))
        key = p.username
        host = p.hostname
        proj = (p.path or "").strip("/")
        if key and host and proj:
            return (
                f"{p.scheme or 'https'}://{host}/api/{proj}/store/",
                f"Sentry sentry_version=7, sentry_key={key}, sentry_client=teknews/1.0",
            )
    except Exception:
        pass
    return None


class SentryHandler(logging.Handler):
    """ارسال غیرمسدودکنندهٔ خطاهای سطح ERROR به Sentry با ضداسپم ۵دقیقه‌ای و سقف‌بودجهٔ روزانه."""

    def __init__(self, daily_limit: int = 150, dedup_sec: int = 300):
        super().__init__(level=logging.ERROR)
        self.daily_limit = daily_limit
        self.dedup_sec = dedup_sec
        self._recent: dict = {}

    def should_send(self, msg: str, dsn: str = "") -> bool:
        dsn = dsn or os.environ.get("SENTRY_DSN", "")
        if not parse_sentry_dsn(dsn):
            return False
        now = time.time()
        self._recent = {k: v for k, v in self._recent.items()
                        if now - v < self.dedup_sec}
        sig = hashlib.sha1((msg or "")[:120].encode("utf-8")).hexdigest()[:16]
        if sig in self._recent:
            return False
        from .budget import spend
        if not spend("sentry", self.daily_limit, "day"):
            return False
        self._recent[sig] = now
        return True

    def emit(self, record: logging.LogRecord):
        try:
            dsn = os.environ.get("SENTRY_DSN", "")
            msg = record.getMessage()
            if not self.should_send(msg, dsn):
                return
            parsed = parse_sentry_dsn(dsn)
            if not parsed:
                return
            store_url, auth_hdr = parsed
            import datetime, threading, uuid
            payload = {
                "event_id": uuid.uuid4().hex,
                "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                "platform": "python",
                "level": record.levelname.lower(),
                "logger": record.name,
                "server_name": "teknews-bot",
                "environment": os.environ.get("MODE", "AUTO"),
                "message": {"formatted": msg[:1000]},
            }
            if record.exc_info:
                payload["extra"] = {"traceback": self.format(record)[:2000]}

            def _post():
                try:
                    import httpx
                    httpx.post(store_url, headers={"X-Sentry-Auth": auth_hdr},
                               json=payload, timeout=5)
                except Exception:
                    pass

            threading.Thread(target=_post, daemon=True).start()
        except Exception:
            pass


def setup_logging(level: str = "INFO") -> logging.Logger:
    root = logging.getLogger("teknews")
    if not root.handlers:
        h = logging.StreamHandler()
        h.setFormatter(JsonFormatter())
        root.addHandler(h)
        root.addHandler(SentryHandler())
    root.setLevel(level)
    return root


log = setup_logging(os.environ.get("LOG_LEVEL", "INFO"))

# ------------------------------------------------------------------ صف Redis


class RedisQueue:
    """صف سادهٔ لیستی Redis با brpop مسدودکننده (asyncio)."""

    def __init__(self, redis_url: str, name: str):
        self._url = redis_url
        self.name = name
        self._redis = None

    async def _client(self):
        if self._redis is None:
            import redis.asyncio as aioredis
            self._redis = aioredis.from_url(self._url, decode_responses=True)
        return self._redis

    async def push(self, payload: dict):
        r = await self._client()
        await r.lpush(self.name, json.dumps(payload, ensure_ascii=False))

    async def pop(self, timeout: int = 5) -> Optional[dict]:
        r = await self._client()
        item = await r.brpop(self.name, timeout=timeout)
        if not item:
            return None
        return json.loads(item[1])


class MemoryQueue:
    """نسخهٔ درون‌حافظه‌ای برای تست‌ها و اجرای مستقل — با yield واقعی."""

    def __init__(self, *_a, **_k):
        self.name = "memory"
        self._items: list = []

    async def push(self, payload: dict):
        self._items.append(payload)

    async def pop(self, timeout: int = 0) -> Optional[dict]:
        if self._items:
            return self._items.pop(0)
        await asyncio.sleep(min(timeout or 1, 2))   # رها کردن event loop
        return None


QUEUES = ["q:raw", "q:clusters", "q:scored", "q:titled", "q:localized", "q:publish"]

# ------------------------------------------------------------------ دیتابیس


def make_engine(database_url: str):
    from sqlalchemy.ext.asyncio import create_async_engine
    if "supabase.com" in database_url or "supabase.co" in database_url:
        # Supabase pooler: SSL اجباری + statement cache خاموش (سازگاری pgbouncer)
        # pool_pre_ping: اتصال‌های مرده قبل از استفاده تست می‌شوند (رفع «connection closed»)
        return create_async_engine(
            database_url,
            pool_pre_ping=True, pool_recycle=300,
            connect_args={"ssl": "require", "statement_cache_size": 0})
    return create_async_engine(database_url, pool_pre_ping=True, pool_recycle=300)


async def init_db(engine):
    """جدول‌ها + pgvector."""
    from sqlalchemy import (Column, DateTime, Float, Integer, String, Text,
                            Boolean, func)
    from sqlalchemy.orm import declarative_base
    from pgvector.sqlalchemy import Vector

    Base = declarative_base()

    class News(Base):
        __tablename__ = "news"
        id = Column(Integer, primary_key=True)
        uid = Column(String(32), unique=True, index=True)
        url = Column(Text)
        title = Column(Text)
        text = Column(Text)
        source_name = Column(String(64))
        lang = Column(String(8))
        credibility = Column(Integer)
        cluster_id = Column(String(32), index=True)
        image_url = Column(Text)
        created_at = Column(DateTime, server_default=func.now())

    class Clusters(Base):
        __tablename__ = "clusters"
        id = Column(String(32), primary_key=True)
        lead_title = Column(Text)
        lead_url = Column(Text)
        sources = Column(Text)                 # JSON list [(name, url)]
        embedding = Column(Vector(384))
        score = Column(Float, default=0)
        breaking = Column(Boolean, default=False)
        unverified = Column(Boolean, default=False)
        published = Column(Boolean, default=False)
        created_at = Column(DateTime, server_default=func.now())

    class Posts(Base):
        __tablename__ = "posts"
        id = Column(Integer, primary_key=True)
        cluster_id = Column(String(32), index=True)
        title = Column(Text)
        summary = Column(Text)
        source_name = Column(String(64))
        source_url = Column(Text)
        message_id = Column(Integer)
        score = Column(Float)
        created_at = Column(DateTime, server_default=func.now())

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return Base


class DbWriter:
    """ذخیرهٔ رویدادها در PostgreSQL — خطا فقط لاگ می‌شود تا خط لوله نایستد."""

    def __init__(self, engine):
        self.engine = engine

    async def _exec(self, sql: str, params: dict):
        from sqlalchemy import text
        try:
            async with self.engine.begin() as c:
                await c.execute(text(sql), params)
        except Exception as e:
            log.warning(f"db write fail: {e}")

    async def save_news(self, d: dict):
        await self._exec(
            "INSERT INTO news (uid, url, title, text, source_name, lang, "
            "credibility, cluster_id, image_url) VALUES (:uid, :url, :title, "
            ":text, :source_name, :lang, :credibility, :cluster_id, :image_url) "
            "ON CONFLICT (uid) DO NOTHING",
            {"uid": d.get("uid") or hashlib.sha1(
                 (d.get("url") or "").encode()).hexdigest()[:16],
             "url": d.get("url"),
             "title": d.get("title"), "text": (d.get("text") or "")[:4000],
             "source_name": d.get("source_name"), "lang": d.get("lang"),
             "credibility": d.get("credibility"),
             "cluster_id": d.get("cluster_id"), "image_url": d.get("image_url")})

    async def save_cluster(self, cl, vec):
        emb = "[" + ",".join(str(float(x)) for x in vec) + "]"
        await self._exec(
            "INSERT INTO clusters (id, lead_title, lead_url, sources, embedding) "
            "VALUES (:id, :lt, :lu, :src, CAST(:emb AS vector)) "
            "ON CONFLICT (id) DO UPDATE SET sources = EXCLUDED.sources",
            {"id": cl.cluster_id, "lt": cl.lead.title, "lu": cl.lead.url,
             "src": str(cl.members), "emb": emb})

    async def news_exists(self, uid: str, url: str = "") -> bool:
        """آیا این خبر قبلاً وارد پایپ‌لاین شده؟ (دید پایدار بین ری‌استارت‌ها)"""
        from sqlalchemy import text
        try:
            async with self.engine.connect() as conn:
                r = await conn.execute(
                    text("SELECT 1 FROM news WHERE uid = :u OR url = :url LIMIT 1"),
                    {"u": uid, "url": url or ""})
                return r.first() is not None
        except Exception:
            return False

    async def filter_unseen_news(self, items: list) -> list:
        """فیلتر دسته‌ای خبرهای جدید در یک کوئری واحد (کاهش ۱۲برابری بار اتصال دیتابیس)."""
        if not items:
            return []
        from sqlalchemy import text
        uids = [i.uid for i in items if getattr(i, "uid", "")]
        urls = [i.url for i in items if getattr(i, "url", "")]
        try:
            async with self.engine.connect() as conn:
                rows = (await conn.execute(
                    text("SELECT uid, url FROM news WHERE uid = ANY(:uids) OR url = ANY(:urls)"),
                    {"uids": uids, "urls": urls})).fetchall()
            seen_u = {r[0] for r in rows if r[0]}
            seen_l = {r[1] for r in rows if r[1]}
            return [i for i in items if i.uid not in seen_u and i.url not in seen_l]
        except Exception:
            return items

    async def last_post_age_minutes(self) -> Optional[float]:
        """چند دقیقه از آخرین پست منتشرشده در جدول posts گذشته است؟"""
        from sqlalchemy import text
        try:
            async with self.engine.connect() as conn:
                row = (await conn.execute(
                    text("SELECT EXTRACT(EPOCH FROM (now() - MAX(created_at))) / 60.0 FROM posts")
                )).first()
                if row and row[0] is not None:
                    return max(0.0, float(row[0]))
        except Exception:
            pass
        return None

    async def title_recent(self, title: str, hours: int = 24) -> bool:
        """آیا همین عنوان در ۲۴ ساعت اخیر منتشر شده؟ (ضد اسپم تکرار)"""
        from sqlalchemy import text
        try:
            async with self.engine.connect() as conn:
                r = await conn.execute(
                    text("SELECT 1 FROM posts WHERE title = :t AND created_at > "
                         f"now() - interval '{int(hours)} hours' LIMIT 1"),
                    {"t": title})
                return r.first() is not None
        except Exception:
            return False

    async def save_post(self, job: dict, message_id=None):
        lead = job.get("lead", {})
        await self._exec(
            "INSERT INTO posts (cluster_id, title, summary, source_name, "
            "source_url, message_id, score) VALUES (:cid, :title, :summary, "
            ":src, :url, :mid, :score)",
            {"cid": job.get("cluster_id"), "title": job.get("post_title"),
             "summary": job.get("summary"), "src": lead.get("source_name"),
             "url": lead.get("url"), "mid": message_id,
             "score": job.get("score")})

# ------------------------------------------------------------------ Supabase REST fallback (Daytona egress permits HTTPS, not Postgres TCP)


class SupabaseRestWriter:
    """Small REST-backed DB adapter for hosts that cannot open Supabase Postgres TCP.

    Posts remain durable in Supabase. News/cluster de-duplication uses the existing
    Upstash/local path; vector search is disabled in REST mode.
    """

    def __init__(self, url: str, key: str):
        self.url = url.strip().rstrip("/") + "/rest/v1"
        self.key = key.strip()
        self._client = None

    async def _request(self, method: str, table: str, *, params=None, json_body=None,
                       prefer: str = "return=minimal"):
        import httpx
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=10)
        # Supabase's modern sb_secret_* keys are not JWTs: send either key type
        # only as apikey. A Bearer header with an sb_secret_* key causes Invalid JWT.
        headers = {
            "apikey": self.key,
            "Content-Type": "application/json",
            "Prefer": prefer,
        }
        try:
            response = await self._client.request(
                method, f"{self.url}/{table}", headers=headers,
                params=params, json=json_body)
            response.raise_for_status()
            return response
        except Exception as e:
            log.warning(f"supabase REST {method} {table} failed: {type(e).__name__}")
            return None

    @staticmethod
    def _in_filter(values: list[str]) -> str:
        def quote(value: str) -> str:
            return '"' + str(value).replace("\\", "\\\\").replace('"', '\\"') + '"'
        return "in.(" + ",".join(quote(v) for v in values) + ")"

    async def filter_unseen_news(self, items: list) -> list:
        if not items:
            return []
        seen_u, seen_l = set(), set()
        uids = list(dict.fromkeys(i.uid for i in items if getattr(i, "uid", "")))
        urls = list(dict.fromkeys(i.url for i in items if getattr(i, "url", "")))
        for column, values, seen in (("uid", uids, seen_u), ("url", urls, seen_l)):
            if not values:
                continue
            response = await self._request(
                "GET", "news", params={"select": column, column: self._in_filter(values)},
                prefer="return=representation")
            if response is not None:
                try:
                    seen.update(row[column] for row in response.json() if row.get(column))
                except Exception:
                    pass
        return [i for i in items if i.uid not in seen_u and i.url not in seen_l]

    async def news_exists(self, uid: str, url: str = "") -> bool:
        for column, value in (("uid", uid), ("url", url)):
            if not value:
                continue
            response = await self._request(
                "GET", "news", params={"select": column, column: f"eq.{value}", "limit": "1"},
                prefer="return=representation")
            if response is not None and response.json():
                return True
        return False

    async def save_news(self, d: dict):
        row = {key: d.get(key) for key in (
            "uid", "url", "title", "text", "source_name", "lang",
            "credibility", "cluster_id", "image_url")}
        row["text"] = (row.get("text") or "")[:4000]
        await self._request(
            "POST", "news", params={"on_conflict": "uid"}, json_body=row,
            prefer="resolution=ignore-duplicates,return=minimal")

    async def save_cluster(self, cl, vec):
        # The vector column is intentionally omitted in REST mode; pgvector
        # similarity is local-only here, while the cluster metadata still persists.
        row = {"id": cl.cluster_id, "lead_title": cl.lead.title,
               "lead_url": cl.lead.url, "sources": str(cl.members)}
        await self._request(
            "POST", "clusters", params={"on_conflict": "id"}, json_body=row,
            prefer="resolution=merge-duplicates,return=minimal")

    async def last_post_age_minutes(self) -> Optional[float]:
        from datetime import datetime, timezone
        response = await self._request(
            "GET", "posts", params={"select": "created_at", "order": "created_at.desc", "limit": "1"},
            prefer="return=representation")
        if response is None:
            return None
        try:
            rows = response.json()
            if not rows or not rows[0].get("created_at"):
                return None
            created = datetime.fromisoformat(rows[0]["created_at"].replace("Z", "+00:00"))
            if created.tzinfo is None:
                created = created.replace(tzinfo=timezone.utc)
            return max(0.0, (datetime.now(timezone.utc) - created).total_seconds() / 60.0)
        except Exception:
            return None

    async def title_recent(self, title: str, hours: int = 24) -> bool:
        from datetime import datetime, timedelta, timezone
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=max(1, int(hours)))).isoformat()
        response = await self._request(
            "GET", "posts", params={"select": "id", "title": f"eq.{title}",
                                      "created_at": f"gte.{cutoff}", "limit": "1"},
            prefer="return=representation")
        return bool(response is not None and response.json())

    async def save_post(self, job: dict, message_id=None):
        lead = job.get("lead", {})
        row = {
            "cluster_id": job.get("cluster_id"),
            "title": job.get("post_title"),
            "summary": job.get("summary"),
            "source_name": lead.get("source_name"),
            "source_url": lead.get("url"),
            "message_id": message_id,
            "score": job.get("score"),
        }
        await self._request("POST", "posts", json_body=row)

    async def close(self):
        if self._client is not None:
            await self._client.aclose()
            self._client = None


# ------------------------------------------------------------------ Upstash REST Cache


class UpstashCache:
    """کلاینت سبک REST برای Upstash Redis — بدون اتصال TCP دائمی، با سقف‌بودجهٔ روزانه."""

    def __init__(self, url: str, token: str, daily_limit: int = 8000):
        self.url = url.strip().strip('"').rstrip("/")
        self.token = token.strip().strip('"')
        self.daily_limit = daily_limit

    def _allowed(self) -> bool:
        from .budget import spend
        return spend("upstash", self.daily_limit, "day")

    async def _cmd(self, args: list):
        if not self.url or not self.token or not self._allowed():
            return None, False
        import httpx
        try:
            async with httpx.AsyncClient(timeout=8) as c:
                r = await c.post(
                    self.url,
                    headers={"Authorization": f"Bearer {self.token}"},
                    json=args)
                r.raise_for_status()
                d = r.json()
                if isinstance(d, dict) and "error" not in d:
                    return d.get("result"), True
        except Exception:
            pass
        return None, False

    async def get(self, key: str) -> Optional[str]:
        res, ok = await self._cmd(["GET", key])
        return res if (ok and isinstance(res, str)) else None

    async def setex(self, key: str, ttl: int, val: str) -> bool:
        res, ok = await self._cmd(["SET", key, val, "EX", int(ttl)])
        return bool(ok and res == "OK")

    async def claim_once(self, key: str, ttl: int = 604800) -> bool:
        """ثبت اتمیک کلید با انقضا (NX): True یعنی جدید است (یا خطای شبکه = failsafe مجاز)؛ False یعنی قبلاً دیده شده."""
        res, ok = await self._cmd(["SET", key, "1", "EX", int(ttl), "NX"])
        if not ok:
            return True               # خطای شبکه یا اتمام بودجه ← خبر را نسوزان
        return res == "OK"


def get_upstash() -> Optional[UpstashCache]:
    """برگرداندن نمونهٔ UpstashCache اگر متغیرهای محیطی تنظیم شده باشند."""
    u = os.environ.get("UPSTASH_REDIS_REST_URL", "").strip().strip('"')
    t = os.environ.get("UPSTASH_REDIS_REST_TOKEN", "").strip().strip('"')
    if u and t:
        return UpstashCache(u, t)
    return None


# ------------------------------------------------------------------ LLM
_LLM_MIN_INTERVAL = 1.0        # فاصلهٔ سبک بین درخواست‌ها
_LLM_LOCK = None
_LLM_LAST_TS = 0.0
_PRIMARY_COOLDOWN_UNTIL = 0.0  # در صورت 429/خطای سرور اصلی، ۶۰ ثانیه مستقیم به fallback می‌رود
_EMBED_MEM_CACHE: dict = {}    # کش درون‌حافظه برای امبدینگ محلی ONNX (بدون تأخیر شبکه)
_FE = None                     # مدل محلی fastembed (تک‌نمونه، بارگذاری تنبل)


class LLMClient:
    """کلاینت OpenAI-compatible با cache در Redis (Upstash یا TCP) و fallback بدون‌کلید."""

    def __init__(self, api_base: str, api_key: str, strong_model: str,
                 small_model: str, embedding_model: str, cache_prefix: str = "llm"):
        self.api_base = api_base.rstrip("/")
        self.api_key = api_key
        self.strong = strong_model
        self.small = small_model
        self.embed_model = embedding_model
        self.cache_prefix = cache_prefix
        self._redis = None

    @property
    def enabled(self) -> bool:
        return bool(self.api_key)

    async def _cache(self):
        if self._redis is None and self.enabled:
            up = get_upstash()
            if up is not None:
                self._redis = up
            elif os.environ.get("REDIS_URL"):
                import redis.asyncio as aioredis
                self._redis = aioredis.from_url(
                    os.environ["REDIS_URL"], decode_responses=True)
        return self._redis

    async def complete(self, system: str, user: str, strength: str = "small",
                       temperature: float = 0.7) -> str:
        """تولید متن. بدون کلید → خالی برمی‌گردد (engineها fallback دارند)."""
        if not self.enabled:
            return ""
        key = hashlib.sha1(f"{system}|{user}|{strength}".encode()).hexdigest()
        cache = None
        try:
            cache = await self._cache()
            if cache:
                hit = await cache.get(f"{self.cache_prefix}:{key}")
                if hit:
                    return hit
        except Exception:
            cache = None                      # Redis در دسترس نیست — بی‌کش
        import asyncio, time as _time
        import httpx
        model = self.strong if strength == "strong" else self.small
        global _LLM_LOCK, _LLM_LAST_TS, _PRIMARY_COOLDOWN_UNTIL
        out = ""
        if _time.monotonic() >= _PRIMARY_COOLDOWN_UNTIL:
            try:
                if _LLM_LOCK is None:
                    _LLM_LOCK = asyncio.Lock()
                async with _LLM_LOCK:
                    gap = _LLM_MIN_INTERVAL - (_time.monotonic() - _LLM_LAST_TS)
                    if gap > 0:
                        await asyncio.sleep(gap)
                    _LLM_LAST_TS = _time.monotonic()
                async with httpx.AsyncClient(timeout=20) as client:
                    r = await client.post(
                        f"{self.api_base}/chat/completions",
                        headers={"Authorization": f"Bearer {self.api_key}"},
                        json={"model": model, "temperature": temperature,
                              "messages": [{"role": "system", "content": system},
                                           {"role": "user", "content": user}]})
                    if r.status_code == 429 or r.status_code >= 500:
                        _PRIMARY_COOLDOWN_UNTIL = _time.monotonic() + 60.0
                    r.raise_for_status()
                    out = r.json()["choices"][0]["message"]["content"].strip()
            except Exception:
                out = ""
        if not out:
            # زنجیرهٔ fallback سریع: ۱) Groq (Qwen 3.8 27B در ۰.۲ ثانیه)  ۲) OpenRouter  ۳) Cloudflare AI  ۴) APInex
            from .budget import spend
            fallbacks = []
            gk = os.environ.get("GROQ_API_KEY", "").strip()
            if gk:
                gb = os.environ.get("GROQ_API_BASE", "https://api.groq.com/openai/v1").strip().rstrip("/")
                gm = os.environ.get(
                    "GROQ_STRONG_MODEL" if strength == "strong" else "GROQ_SMALL_MODEL",
                    "qwen/qwen3.8-27b"
                ).strip()
                fallbacks.append(("groq", 12000, gb, gk, gm))
            ork = os.environ.get("OPENROUTER_API_KEY", "").strip()
            if ork:
                orb = os.environ.get("OPENROUTER_API_BASE", "https://openrouter.ai/api/v1").strip().rstrip("/")
                orm = os.environ.get(
                    "OPENROUTER_STRONG_MODEL" if strength == "strong" else "OPENROUTER_SMALL_MODEL",
                    "baidu/ernie-5.5-flash-preview:free" if strength == "strong" else "openrouter/free"
                ).strip()
                fallbacks.append(("openrouter", 180, orb, ork, orm))
            cf_url = os.environ.get("CF_WORKER_URL", "").strip().rstrip("/")
            cf_sec = os.environ.get("CF_WORKER_SECRET", "").strip()
            if cf_url and cf_sec:
                cfm = os.environ.get(
                    "CF_AI_STRONG_MODEL" if strength == "strong" else "CF_AI_SMALL_MODEL",
                    "@cf/meta/llama-3.1-8b-instruct-fast"
                ).strip()
                fallbacks.append(("cf_ai", 2000, f"{cf_url}/v1", cf_sec, cfm))
            fb_base = os.environ.get("LLM_FALLBACK_API_BASE", "").strip().rstrip("/")
            fb_key = os.environ.get("LLM_FALLBACK_API_KEY", "").strip()
            if fb_base and fb_key:
                fb_model = os.environ.get(
                    "LLM_FALLBACK_STRONG" if strength == "strong"
                    else "LLM_FALLBACK_SMALL", "").strip() or model
                fallbacks.append(("apinex", 5000, fb_base, fb_key, fb_model))

            for fb_name, fb_limit, fbase, fkey, fmodel in fallbacks:
                if out:
                    break
                if not spend(fb_name, fb_limit, "day"):
                    continue
                try:
                    async with httpx.AsyncClient(timeout=20) as client:
                        r = await client.post(
                            f"{fbase}/chat/completions",
                            headers={"Authorization": f"Bearer {fkey}"},
                            json={"model": fmodel, "temperature": temperature,
                                  "messages": [{"role": "system", "content": system},
                                               {"role": "user", "content": user}]})
                        r.raise_for_status()
                        out = r.json()["choices"][0]["message"]["content"].strip()
                except Exception:
                    out = ""
        if not out:
            return ""                         # خطا/سهمیه/شبکه → engineها fallback دارند
        if cache:
            try:
                await cache.setex(f"{self.cache_prefix}:{key}", 3600, out)
            except Exception:
                pass
        return out

    async def embed(self, text: str) -> list:
        """embedding معنایی — مدل چندزبانهٔ محلی (ONNX کوانتیزه، فارسی/انگلیسی)؛ سپس fallback هشی.

        ⚠️ فضا باید یکدست بماند؛ فقط همین مدل یا hash — هرگز دو مدل با هم ادغام نشوند.
        """
        from .pure import hash_embed
        key = hashlib.sha1(f"emb384m|{text}".encode()).hexdigest()
        if key in _EMBED_MEM_CACHE:
            return _EMBED_MEM_CACHE[key]
        vec = None
        # ۱) مدل چندزبانهٔ محلی (paraphrase-multilingual-MiniLM-L12-v2 — int8) — بدون شبکه
        try:
            import asyncio
            from . import local_embed
            v = await asyncio.to_thread(local_embed.embed_one, text[:1000])
            vec = [float(x) for x in v]
        except Exception as e:
            log.warning("embed local failed; hash fallback",
                        extra={"context": {"err": str(e)}})
        if vec is None or len(vec) != 384:
            vec = hash_embed(text, 384)       # یکدست‌سازی بُعد با pgvector(384)
        if len(_EMBED_MEM_CACHE) > 2000:
            _EMBED_MEM_CACHE.clear()
        _EMBED_MEM_CACHE[key] = vec
        return vec
