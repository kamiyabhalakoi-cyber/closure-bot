"""② موتور پالایش و حذف تکراری — نرمال‌سازی URL + شباهت معنایی (pgvector)
+ خوشه‌بندی رویدادها. ورودی q:raw → خروجی q:clusters
"""
from __future__ import annotations

import json
from pathlib import Path

from .pure import Cluster, NewsItem, hash_embed, is_near_dup, normalize_url


def dedup_key(item_dict: dict) -> str:
    """کلید دقیق: hash از URL نرمال‌شده."""
    return normalize_url(item_dict.get("url", ""))


class Deduplicator:
    """یک خبر تکراری هرگز وارد صف نمی‌شود؛ اخبار یک رویداد در یک خوشه."""

    def __init__(self, queue_in, queue_out, llm=None, similarity: float = 0.56,
                 vector_search=None, seen_file: str = "data/seen_urls.txt"):
        self.q_in = queue_in
        self.q_out = queue_out
        self.llm = llm
        self.similarity = similarity
        # vector_search(vec) -> Optional[cluster_id] — جست‌وجوی pgvector
        self.vector_search = vector_search
        self._seen_file = Path(seen_file)
        self._use_remote_seen = (seen_file == "data/seen_urls.txt")
        self._url_seen: set = set()
        if self._seen_file.exists():
            self._url_seen = set(self._seen_file.read_text(encoding="utf-8").split())
        self._clusters: dict = {}          # cluster_id -> Cluster

    async def _embed(self, item: NewsItem) -> list:
        if self.llm is not None:
            return await self.llm.embed(item.title + " " + item.text[:500])
        return hash_embed(item.title + " " + item.text[:500])

    async def handle(self, item_dict: dict) -> bool:
        """True اگر خبر جدیدِ پردازش‌شده. خوشه را به خروجی می‌فرستد."""
        key = dedup_key(item_dict)
        if key in self._url_seen:
            return False
        self._url_seen.add(key)
        try:
            self._seen_file.parent.mkdir(parents=True, exist_ok=True)
            with self._seen_file.open("a", encoding="utf-8") as f:
                f.write(key + "\n")
        except Exception:
            pass
        if self._use_remote_seen:
            import hashlib
            from .infra import get_upstash
            up = get_upstash()
            if up is not None:
                uh = hashlib.sha1(key.encode("utf-8")).hexdigest()[:20]
                if not await up.claim_once(f"seen:{uh}", ttl=604800):
                    return False

        item = NewsItem(**{k: v for k, v in item_dict.items()
                          if k in NewsItem.__dataclass_fields__})
        vec = await self._embed(item)

        # ۱) جست‌وجوی معنایی در pgvector — نزدیک‌ترین همسایهٔ اجرای قبلی
        db_host = None
        if self.vector_search is not None:
            db_host = await self.vector_search(vec)   # (id, lead_title, embedding) | str | None

        # ۲) همیشه مقایسه با خوشه‌های درون‌حافظه — ادغام تکرارهای همین اجرا
        #    نباید قربانیِ پیدا شدن همسایهٔ قدیمیِ DB شود (باگ تفکیک ۷خوشه‌ای)
        host_id = None
        for cid, cl in self._clusters.items():
            if is_near_dup(vec, cl.embedding, self.similarity,
                           item.title, cl.lead.title):
                host_id = cid
                break

        if host_id is None and db_host:
            hid, htitle, hvec = db_host if isinstance(db_host, tuple) \
                else (db_host, "", None)
            if hid not in self._clusters and hvec and \
                    is_near_dup(vec, hvec, self.similarity, item.title, htitle):
                # تکرارِ همان داستان از اجرای قبلی — نه خوشهٔ نو، نه پست تازه
                from .infra import log
                log.info("dedup skip: story known from previous run",
                         extra={"context": {"host": hid, "title": item.title[:60]}})
                return False

        if host_id and host_id in self._clusters:
            cl = self._clusters[host_id]
            cl.members.append((item.source_name, item.url))
        else:
            cid = item.uid
            cl = Cluster(cluster_id=cid, lead=item,
                         members=[(item.source_name, item.url)], embedding=vec)
            self._clusters[cid] = cl

        if getattr(self, "db", None):
            await self.db.save_cluster(cl, vec)
        await self.q_out.push({
            "cluster_id": cl.cluster_id,
            "lead": cl.lead.__dict__,
            "members": cl.members,
            "embedding": cl.embedding,
        })
        return True

    async def run(self):
        from .infra import log
        while True:
            msg = await self.q_in.pop(timeout=5)
            if msg is None:
                continue
            try:
                await self.handle(msg)
            except Exception as e:
                log.error(f"dedup fail: {e}")
