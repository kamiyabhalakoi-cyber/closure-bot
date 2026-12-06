"""① موتور جمع‌آوری — RSS/Atom، APIهای رسمی، منابع دولتی.
asyncio + retry/backoff + رعایت robots.txt — بدون اسکرپ تهاجمی.
خروجی: NewsItem → صف q:raw
"""
from __future__ import annotations

import asyncio
import random
import time
from pathlib import Path

import yaml

from .pure import NewsItem
from .writer import strip_html


def load_sources(path: str = "config/sources.yaml") -> list:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return [src for src in data["sources"] if src.get("enabled", True)]


async def _backoff(coro_factory, retries: int = 3):
    """فراخوانی با retry و backoff؛ خطاهای ۴xx غیرموقتی دوباره درخواست نمی‌شوند."""
    for attempt in range(retries):
        try:
            return await coro_factory()
        except Exception as e:
            status = getattr(getattr(e, "response", None), "status_code", None)
            if status is not None and status < 500 and status != 429:
                raise
            if attempt == retries - 1:
                raise
            await asyncio.sleep(2 ** attempt + random.random())


def unwrap_link(url: str) -> str:
    """لینک واسط (Bing News apiclick) را به لینک اصلی مقاله برگردان."""
    from urllib.parse import urlparse, parse_qs
    try:
        p = urlparse(url)
        if "bing.com" in p.netloc and "apiclick" in p.path:
            q = parse_qs(p.query)
            for key in ("url", "u"):
                if q.get(key):
                    real = q[key][0]
                    if real.startswith("http"):
                        return real
    except Exception:
        pass
    return url


def _parse_feed_sync(xml_bytes: bytes, src: dict) -> list:
    """پارس RSS/Atom با feedparser (در thread جدا)."""
    import feedparser
    items = []
    feed = feedparser.parse(xml_bytes)
    for e in feed.entries[:15]:
        title = strip_html(e.get("title") or "").strip()
        link = unwrap_link((e.get("link") or "").strip())
        if not title or not link:
            continue
        text = strip_html(e.get("summary") or "")[:1200]
        img = ""
        if e.get("media_content"):
            img = e["media_content"][0].get("url", "")
        elif e.get("enclosures"):
            img = e["enclosures"][0].get("href", "")
        items.append(NewsItem(
            title=title, url=link, text=text,
            source_name=src["name"], source_type=src["type"],
            lang=src.get("lang", "en"), credibility=src.get("credibility", 5),
            topic=src.get("topic", "tech"),
            published_at=time.time(), image_url=img))
    return items


def robots_allowed(url: str) -> bool:
    """رعایت robots.txt برای انواع web."""
    from urllib import robotparser
    from urllib.parse import urlparse
    p = urlparse(url)
    rp = robotparser.RobotFileParser()
    try:
        rp.set_url(f"{p.scheme}://{p.netloc}/robots.txt")
        rp.read()
        return rp.can_fetch("*", url)
    except Exception:
        return True


async def _source_get(client, url: str, params: dict | None = None):
    """GET مستقیم یا از مسیر پروکسی امن Supabase Edge؛ query در بدنه می‌رود تا لاگ URL افشا نشود."""
    import httpx
    import os

    proxy_url = os.environ.get("TEKNEWS_PROXY_URL", "").strip()
    proxy_token = os.environ.get("TEKNEWS_PROXY_TOKEN", "").strip()
    if proxy_url:
        if not proxy_token:
            raise RuntimeError("TEKNEWS_PROXY_TOKEN is required when TEKNEWS_PROXY_URL is set")
        target_url = httpx.URL(url)
        if params:
            target_url = target_url.copy_merge_params(params)
        target = str(target_url)
        response = await client.post(
            proxy_url,
            json={"url": target},
            headers={"X-TekNews-Proxy-Key": proxy_token},
            timeout=35,
        )
    else:
        response = await client.get(url, params=params)
    response.raise_for_status()
    return response


def _safe_exception(exc: Exception) -> str:
    """خلاصهٔ امن: host/status/علت اتصال، بدون query که ممکن است کلید API داشته باشد."""
    try:
        import httpx
        if isinstance(exc, httpx.HTTPStatusError):
            host = exc.response.headers.get("x-teknews-upstream-host") or exc.request.url.host
            return f"HTTP {exc.response.status_code} host={host}"
        if isinstance(exc, httpx.RequestError):
            request = getattr(exc, "request", None)
            host = request.url.host if request is not None else "unknown"
            cause = exc.__cause__ or exc.__context__
            detail = (f"{type(cause).__name__}: {cause}" if cause else "no transport detail")
            return f"{type(exc).__name__} host={host} cause={detail[:180]}"
    except Exception:
        pass
    import re
    text = str(exc)
    text = re.sub(r"""https?://[^\s'\"<>]+""", "[URL]", text)
    text = re.sub(r"(?i)(api[_-]?key|token|secret|password)=([^&\s]+)",
                  r"\1=[REDACTED]", text)
    return f"{type(exc).__name__}: {text[:220]}"


# --------------------------------------------------------------- APIهای رسمی

async def fetch_hn(src: dict) -> list:
    import httpx
    async with httpx.AsyncClient(timeout=20) as c:
        ids = (await _backoff(lambda: _source_get(
            c, f"{src['url']}/v0/topstories.json"))).json()[:15]
        items = []
        for i in ids:
            r = await _backoff(lambda: _source_get(
                c, f"{src['url']}/v0/item/{i}.json"))
            d = r.json() or {}
            if d.get("url") and d.get("title"):
                items.append(NewsItem(
                    title=d["title"], url=d["url"], text=d.get("text", "")[:1200],
                    source_name=src["name"], source_type="hn",
                    lang="en", credibility=src.get("credibility", 5),
                    published_at=float(d.get("time", time.time()))))
        return items


async def fetch_github(src: dict) -> list:
    import httpx
    import os
    headers = {"Accept": "application/vnd.github+json",
               "User-Agent": "teknews-collector"}
    if os.environ.get("GITHUB_TOKEN") and not os.environ.get("TEKNEWS_PROXY_URL"):
        headers["Authorization"] = f"Bearer {os.environ['GITHUB_TOKEN']}"
    async with httpx.AsyncClient(timeout=20, headers=headers) as c:
        r = await _backoff(lambda: _source_get(
            c, f"{src['url']}/search/repositories",
            params={"q": "stars:>500", "sort": "updated", "per_page": 10}))
        items = []
        for repo in r.json().get("items", []):
            fn = repo["full_name"]
            items.append(NewsItem(
                title=f"{fn} — {repo.get('description') or 'repo'}",
                url=repo["html_url"], text=(repo.get("description") or "")[:1200],
                source_name=src["name"], source_type="github",
                lang="en", credibility=src.get("credibility", 5),
                published_at=time.time(),
                image_url=f"https://opengraph.githubassets.com/1/{fn}"))
        return items


async def fetch_gdelt(src: dict) -> list:
    import httpx
    params = {"query": "(technology OR artificial intelligence)",
              "mode": "artlist", "maxrecords": 15, "format": "json"}
    async with httpx.AsyncClient(timeout=25) as c:
        try:
            r = await _source_get(c, src["url"], params=params)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code != 429:
                raise
            # GDELT documents a minimum five-second interval; use one delayed retry only.
            await asyncio.sleep(8)
            r = await _source_get(c, src["url"], params=params)
        except httpx.RequestError:
            r = await _backoff(lambda: _source_get(c, src["url"], params=params))
        if "json" not in r.headers.get("content-type", "").lower():
            raise ValueError("GDELT returned a non-JSON response")
        try:
            arts = r.json().get("articles", [])
        except ValueError as exc:
            raise ValueError("GDELT returned malformed JSON") from exc
    items = []
    for art in arts:
        items.append(NewsItem(
            title=art.get("title", ""), url=art.get("url", ""),
            text=art.get("seendate", ""), source_name=src["name"],
            source_type="gdelt", lang="en",
            credibility=src.get("credibility", 5), published_at=time.time()))
    return [i for i in items if i.title and i.url]


async def fetch_guardian(src: dict) -> list:
    """واکشی اخبار فناوری از API رسمی گاردین (متن کامل گزارش + تصویر اصلی)."""
    import httpx, os
    from .budget import spend
    key = os.environ.get("GUARDIAN_API_KEY", "").strip()
    if not key or not spend("guardian", 1000, "day"):   # سقف ۱۰۰۰/روز (زیر سهمیهٔ ۵۰۰۰تایی)
        return []
    async with httpx.AsyncClient(timeout=20) as c:
        r = await _backoff(lambda: _source_get(
            c, src.get("url") or "https://content.guardianapis.com/search",
            params={
                "section": src.get("section", "technology"),
                "show-fields": "trailText,bodyText,thumbnail",
                "page-size": 12,
                "api-key": key,
            }))
        res = (r.json().get("response") or {}).get("results") or []
        items = []
        for a in res:
            f = a.get("fields") or {}
            title = (a.get("webTitle") or "").strip()
            url = (a.get("webUrl") or "").strip()
            if not title or not url:
                continue
            body = (f.get("bodyText") or f.get("trailText") or "")[:1500]
            img = (f.get("thumbnail") or "").strip()
            items.append(NewsItem(
                title=title, url=url, text=body,
                source_name=src["name"], source_type="guardian", lang="en",
                credibility=src.get("credibility", 9),
                topic=src.get("topic", "tech"),
                published_at=time.time(), image_url=img))
        return items


async def fetch_gnews(src: dict) -> list:
    """واکشی سرخط‌های فناوری از GNews.io همراه با تصویر اصلی خبر (سقف ۸۵ درخواست/روز)."""
    import httpx, os
    from .budget import spend
    key = os.environ.get("GNEWS_API_KEY", "").strip()
    if not key or not spend("gnews", 85, "day"):
        return []
    async with httpx.AsyncClient(timeout=20) as c:
        r = await _backoff(lambda: _source_get(
            c, src.get("url") or "https://gnews.io/api/v4/top-headlines",
            params={
                "category": "technology",
                "lang": src.get("lang", "en"),
                "max": 10,
                "apikey": key,
            }))
        items = []
        for a in r.json().get("articles", []):
            title = (a.get("title") or "").strip()
            url = (a.get("url") or "").strip()
            if not title or not url:
                continue
            desc = ((a.get("description") or "") + " " + (a.get("content") or "")).strip()[:1200]
            img = (a.get("image") or "").strip()
            items.append(NewsItem(
                title=title, url=url, text=desc,
                source_name=src["name"], source_type="gnews",
                lang=src.get("lang", "en"),
                credibility=src.get("credibility", 7),
                topic=src.get("topic", "tech"),
                published_at=time.time(), image_url=img))
        return items


async def fetch_newsdata(src: dict) -> list:
    """واکشی اخبار فناوری انگلیسی و فارسی از NewsData.io (سقف ۱۶۰ درخواست/روز)."""
    import httpx, os
    from .budget import spend
    key = os.environ.get("NEWSDATA_API_KEY", "").strip()
    if not key or not spend("newsdata", 160, "day"):
        return []
    async with httpx.AsyncClient(timeout=20) as c:
        r = await _backoff(lambda: _source_get(
            c, src.get("url") or "https://newsdata.io/api/1/latest",
            params={
                "apikey": key,
                "category": "technology",
                "language": src.get("lang", "en,fa"),
            }))
        items = []
        for a in (r.json().get("results") or [])[:12]:
            title = (a.get("title") or "").strip()
            url = (a.get("link") or "").strip()
            if not title or not url:
                continue
            desc = (a.get("description") or "")[:1200]
            img = (a.get("image_url") or "").strip()
            lang = "fa" if (a.get("language") or "").lower().startswith("pe") or (a.get("language") or "").lower() == "fa" else "en"
            items.append(NewsItem(
                title=title, url=url, text=desc,
                source_name=src["name"], source_type="newsdata",
                lang=lang, credibility=src.get("credibility", 7),
                topic=src.get("topic", "tech"),
                published_at=time.time(), image_url=img))
        return items


async def fetch_newsapi(src: dict) -> list:
    import httpx, os
    from .budget import spend
    key = os.environ.get("NEWSAPI_KEY", "")
    if not key:
        return []
    if not spend("newsapi", 90, "day"):    # سقف ۹۰ درخواست/روز (زیر سهمیهٔ ۱۰۰تایی)
        return []
    async with httpx.AsyncClient(timeout=20) as c:
        r = await _backoff(lambda: _source_get(c, src["url"], params={
            "category": "technology", "language": "en", "pageSize": 15,
            "apiKey": key}))
        items = []
        for a in r.json().get("articles", []):
            items.append(NewsItem(
                title=a.get("title") or "", url=a.get("url") or "",
                text=(a.get("description") or "")[:1200],
                source_name=src["name"], source_type="newsapi", lang="en",
                credibility=src.get("credibility", 5),
                published_at=time.time(), image_url=a.get("urlToImage") or ""))
        return [i for i in items if i.title and i.url]


def _parse_yt_feed_sync(xml_bytes: bytes, src: dict) -> list:
    import feedparser
    feed = feedparser.parse(xml_bytes)
    items = []
    for e in feed.entries[:8]:
        title = (e.get("title") or "").strip()
        link = (e.get("link") or "").strip()
        vid = (e.get("yt_videoid") or "").strip()
        if not title or not link:
            continue
        desc = (e.get("summary") or "")[:1200]
        img = f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg" if vid else ""
        items.append(NewsItem(
            title=title, url=link, text=desc,
            source_name=src["name"], source_type="youtube",
            lang=src.get("lang", "en"), credibility=src.get("credibility", 8),
            topic=src.get("topic", "tech"), published_at=time.time(),
            image_url=img))
    return items


async def fetch_youtube(src: dict) -> list:
    """واکشی ویدیوهای جدید کانال رسمی یوتیوب: اول Data API v3، و در صورت 403/اتمام بودجه، fallback خودکار به فید رسمی XML."""
    import httpx, os
    from .budget import spend
    cid = (src.get("channel_id") or "").strip()
    if not cid:
        return []
    key = os.environ.get("YOUTUBE_API_KEY", "").strip()
    if key and cid.startswith("UC") and spend("youtube", 250, "day"):
        uploads_id = "UU" + cid[2:]
        try:
            async with httpx.AsyncClient(timeout=15) as c:
                r = await _source_get(
                    c, "https://www.googleapis.com/youtube/v3/playlistItems",
                    params={"part": "snippet", "playlistId": uploads_id,
                            "maxResults": 8, "key": key})
                if r.status_code == 200:
                    items = []
                    for it in r.json().get("items", []):
                        sn = it.get("snippet") or {}
                        vid = (sn.get("resourceId") or {}).get("videoId") or ""
                        title = (sn.get("title") or "").strip()
                        if not vid or not title:
                            continue
                        thumbs = sn.get("thumbnails") or {}
                        img = ((thumbs.get("maxres") or thumbs.get("high") or
                                thumbs.get("medium") or {}).get("url") or
                               f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg")
                        items.append(NewsItem(
                            title=title,
                            url=f"https://www.youtube.com/watch?v={vid}",
                            text=(sn.get("description") or "")[:1200],
                            source_name=src["name"], source_type="youtube",
                            lang=src.get("lang", "en"),
                            credibility=src.get("credibility", 8),
                            topic=src.get("topic", "tech"),
                            published_at=time.time(), image_url=img))
                    if items:
                        return items
        except Exception:
            pass
    # Fallback خودکار به فید رسمی XML یوتیوب (بدون نیاز به کلید یا در صورت محدودیت API key)
    feed_url = src.get("url") or f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}"
    async with httpx.AsyncClient(timeout=20) as c:
        r = await _backoff(lambda: _source_get(c, feed_url))
        return await asyncio.to_thread(_parse_yt_feed_sync, r.content, src)


async def fetch_source(src: dict) -> list:
    """dispatcher بر اساس type."""
    t = src["type"]
    if t in ("rss", "reddit", "arxiv", "web"):
        if t == "web" and not robots_allowed(src["url"]):
            return []
        import httpx
        import os
        url = src["url"]
        proxy_enabled = bool(os.environ.get("TEKNEWS_PROXY_URL", "").strip())
        if src.get("scraper") and not proxy_enabled:
            import os
            from urllib.parse import quote
            from .budget import spend
            cf_url = os.environ.get("CF_WORKER_URL", "").strip().rstrip("/")
            cf_sec = os.environ.get("CF_WORKER_SECRET", "").strip()
            if cf_url and cf_sec and spend("cf_worker", 50000, "day"):
                try:
                    async with httpx.AsyncClient(timeout=25) as c:
                        rcf = await c.get(
                            f"{cf_url}/proxy",
                            params={"url": src["url"]},
                            headers={"X-Edge-Key": cf_sec})
                        if rcf.status_code == 200 and rcf.content:
                            parsed = await asyncio.to_thread(_parse_feed_sync, rcf.content, src)
                            if parsed:
                                return parsed
                except Exception:
                    pass
            sk = os.environ.get("SCRAPERAPI_KEY", "").strip()
            # سقف ۸۰۰ درخواست/ماه؛ تمام شد → خودکار برگشت به fallback_url (بینگ)
            if sk and spend("scraperapi", 800, "month"):
                url = ("http://api.scraperapi.com?api_key=" + sk +
                       "&url=" + quote(src["url"], safe=""))
            elif src.get("fallback_url"):
                url = src["fallback_url"]
        async with httpx.AsyncClient(timeout=60) as c:
            try:
                r = await _backoff(lambda: _source_get(c, url))
            except Exception:
                if not (src.get("scraper") and proxy_enabled and src.get("fallback_url")):
                    raise
                r = await _backoff(lambda: _source_get(c, src["fallback_url"]))
            parsed = await asyncio.to_thread(_parse_feed_sync, r.content, src)
            if not parsed and src.get("scraper") and proxy_enabled and src.get("fallback_url"):
                r = await _backoff(lambda: _source_get(c, src["fallback_url"]))
                parsed = await asyncio.to_thread(_parse_feed_sync, r.content, src)
            return parsed
    if t == "hn":
        return await fetch_hn(src)
    if t == "github":
        return await fetch_github(src)
    if t == "gdelt":
        return await fetch_gdelt(src)
    if t == "newsapi":
        return await fetch_newsapi(src)
    if t == "guardian":
        return await fetch_guardian(src)
    if t == "gnews":
        return await fetch_gnews(src)
    if t == "newsdata":
        return await fetch_newsdata(src)
    if t == "youtube":
        return await fetch_youtube(src)
    return []


class Collector:
    """حلقهٔ جمع‌آوری: یک task asyncio به‌ازای هر منبع با بازهٔ پایش خودش."""

    def __init__(self, sources: list, queue, seen: set = None):
        self.sources = sources
        self.queue = queue
        self.seen = seen or set()

    async def _loop(self, src: dict):
        from .infra import log
        from .verify import is_tech_relevant
        while True:
            try:
                fetched = await fetch_source(src)
                batch = [it for it in fetched
                         if it.uid not in self.seen and is_tech_relevant(it.title, it.text, src.get("name", ""))]
                for it in batch:
                    self.seen.add(it.uid)
                db = getattr(self, "db", None)
                if db is not None and batch:
                    if hasattr(db, "filter_unseen_news"):
                        batch = await db.filter_unseen_news(batch)
                    else:
                        batch = [it for it in batch if not await db.news_exists(it.uid, it.url)]
                for item in batch:
                    if db is not None:
                        await db.save_news({**item.__dict__, "uid": item.uid})
                    await self.queue.push(item.__dict__)
                log.info(f"collector ok {src['name']} fetched={len(fetched)} queued={len(batch)}")
            except Exception as e:
                log.error(f"collector fail {src['name']}: {_safe_exception(e)}")
            await asyncio.sleep(src.get("interval_min", 30) * 60)

    async def run(self):
        await asyncio.gather(*(self._loop(s) for s in self.sources))
