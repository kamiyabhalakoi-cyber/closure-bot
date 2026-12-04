"""دیتابیس SQLite (با aiosqlite)."""
from __future__ import annotations

import logging
from datetime import datetime, timezone

import aiosqlite

from .extractor import NewsItem

log = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id    INTEGER PRIMARY KEY,
    provinces  TEXT NOT NULL DEFAULT 'all',
    active     INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS news (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    hash       TEXT UNIQUE NOT NULL,
    title      TEXT,
    text       TEXT NOT NULL,
    url        TEXT,
    source     TEXT,
    kind       TEXT,
    provinces  TEXT,
    ts         TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sent_log (
    user_id INTEGER NOT NULL,
    news_id INTEGER NOT NULL,
    ts      TEXT NOT NULL,
    PRIMARY KEY (user_id, news_id)
);
CREATE TABLE IF NOT EXISTS channels (
    username TEXT PRIMARY KEY,
    added_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT
);
CREATE TABLE IF NOT EXISTS votes (
    news_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    vote    TEXT NOT NULL,
    ts      TEXT NOT NULL,
    PRIMARY KEY (news_id, user_id)
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Database:
    def __init__(self, path: str):
        self.path = path
        self._db: aiosqlite.Connection | None = None

    async def init(self) -> None:
        self._db = await aiosqlite.connect(self.path)
        self._db.row_factory = aiosqlite.Row
        await self._db.executescript(SCHEMA)
        await self._db.commit()
        log.info("database ready: %s", self.path)

    @property
    def db(self) -> aiosqlite.Connection:
        assert self._db is not None, "Database not initialized"
        return self._db

    async def close(self) -> None:
        if self._db:
            await self._db.close()

    # ----- کاربران -----
    async def upsert_user(self, user_id: int, provinces: str = "all") -> None:
        await self.db.execute(
            """INSERT INTO users (user_id, provinces, active, created_at)
               VALUES (?, ?, 1, ?)
               ON CONFLICT(user_id) DO UPDATE SET active=1, provinces=excluded.provinces""",
            (user_id, provinces, _now()),
        )
        await self.db.commit()

    async def ensure_user(self, user_id: int) -> None:
        """ثبت کاربر در اولین تعامل — بدون فعال‌سازی مجدد کاربری که /stop زده."""
        await self.db.execute(
            """INSERT INTO users (user_id, provinces, active, created_at)
               VALUES (?, 'all', 1, ?)
               ON CONFLICT(user_id) DO NOTHING""",
            (user_id, _now()),
        )
        await self.db.commit()

    async def set_user_provinces(self, user_id: int, provinces: str) -> None:
        await self.db.execute(
            "UPDATE users SET provinces=?, active=1 WHERE user_id=?",
            (provinces, user_id),
        )
        await self.db.commit()

    async def deactivate_user(self, user_id: int) -> None:
        await self.db.execute("UPDATE users SET active=0 WHERE user_id=?", (user_id,))
        await self.db.commit()

    async def get_user(self, user_id: int):
        cur = await self.db.execute("SELECT * FROM users WHERE user_id=?", (user_id,))
        return await cur.fetchone()

    async def get_active_users(self):
        cur = await self.db.execute("SELECT * FROM users WHERE active=1")
        return await cur.fetchall()

    # ----- اخبار -----
    async def news_exists(self, h: str) -> bool:
        cur = await self.db.execute("SELECT 1 FROM news WHERE hash=?", (h,))
        return await cur.fetchone() is not None

    async def save_news(self, item: NewsItem) -> int | None:
        """خبر را ذخیره می‌کند؛ اگر تکراری باشد None برمی‌گرداند."""
        if await self.news_exists(item.hash):
            return None
        cur = await self.db.execute(
            """INSERT INTO news (hash, title, text, url, source, kind, provinces, ts)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (item.hash, item.title, item.text, item.url, item.source,
             item.kind, ",".join(item.provinces), _now()),
        )
        await self.db.commit()
        return cur.lastrowid

    async def recent_news(self, limit: int = 5):
        cur = await self.db.execute(
            "SELECT * FROM news ORDER BY id DESC LIMIT ?", (limit,)
        )
        return await cur.fetchall()

    async def get_setting(self, key: str) -> str | None:
        cur = await self.db.execute(
            "SELECT value FROM settings WHERE key = ?", (key,))
        row = await cur.fetchone()
        return row["value"] if row else None

    async def set_setting(self, key: str, value: str) -> None:
        await self.db.execute(
            "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, value))
        await self.db.commit()

    async def settings_like(self, prefix: str, limit: int = 5) -> list:
        cur = await self.db.execute(
            "SELECT key, value FROM settings WHERE key LIKE ? "
            "ORDER BY CAST(value AS INTEGER) DESC LIMIT ?",
            (f"{prefix}%", limit))
        return await cur.fetchall()

    async def record_vote(self, news_id: int, user_id: int, vote: str) -> None:
        await self.db.execute(
            "INSERT OR REPLACE INTO votes (news_id, user_id, vote, ts) VALUES (?, ?, ?, ?)",
            (news_id, user_id, vote, datetime.now().isoformat()))
        await self.db.commit()

    async def vote_counts(self, news_id: int) -> tuple[int, int]:
        cur = await self.db.execute(
            "SELECT vote, COUNT(*) AS n FROM votes WHERE news_id=? GROUP BY vote", (news_id,))
        rows = await cur.fetchall()
        ok = sum(r["n"] for r in rows if r["vote"] == "ok")
        no = sum(r["n"] for r in rows if r["vote"] == "no")
        return ok, no

    async def search_news(self, query: str, limit: int = 8) -> list:
        cur = await self.db.execute(
            "SELECT * FROM news WHERE text LIKE ? OR title LIKE ? ORDER BY id DESC LIMIT ?",
            (f"%{query}%", f"%{query}%", limit))
        return await cur.fetchall()

    async def merge_source(self, news_id: int, source: str) -> None:
        """منبع جدید را به ردیف خبر موجود اضافه می‌کند (ادغام منابع)."""
        if not source:
            return
        cur = await self.db.execute("SELECT source FROM news WHERE id=?", (news_id,))
        row = await cur.fetchone()
        if row is None:
            return
        parts = [s.strip() for s in (row["source"] or "").split("·")]
        if source.strip() not in parts:
            parts.append(source.strip())
            await self.db.execute(
                "UPDATE news SET source=? WHERE id=?", (" · ".join(p for p in parts if p), news_id))
            await self.db.commit()

    async def mark_sent(self, user_id: int, news_id: int) -> None:
        await self.db.execute(
            "INSERT OR IGNORE INTO sent_log (user_id, news_id, ts) VALUES (?, ?, ?)",
            (user_id, news_id, _now()),
        )
        await self.db.commit()

    # ----- آمار -----
    async def stats(self) -> dict:
        cur = await self.db.execute("SELECT COUNT(*) c FROM users WHERE active=1")
        users = (await cur.fetchone())["c"]
        cur = await self.db.execute("SELECT COUNT(*) c FROM news")
        news = (await cur.fetchone())["c"]
        cur = await self.db.execute("SELECT COUNT(*) c FROM sent_log")
        sent = (await cur.fetchone())["c"]
        return {"users": users, "news": news, "sent": sent}

    # ----- کانال‌ها -----
    async def add_channel(self, username: str) -> None:
        await self.db.execute(
            "INSERT OR IGNORE INTO channels (username, added_at) VALUES (?, ?)",
            (username, _now()),
        )
        await self.db.commit()

    async def remove_channel(self, username: str) -> None:
        await self.db.execute("DELETE FROM channels WHERE username=?", (username,))
        await self.db.commit()

    async def list_channels(self) -> list[str]:
        cur = await self.db.execute("SELECT username FROM channels")
        rows = await cur.fetchall()
        return [r["username"] for r in rows]
