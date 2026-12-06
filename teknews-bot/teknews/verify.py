# -*- coding: utf-8 -*-
"""③ موتور ارزیابی و راستی‌آزمایی — امتیاز اهمیت، دسته‌بندی، سیاست انتشار.

سیاست جدید: برچسب «تأییدنشده» حذف شد؛ خبر تک‌منبعیِ کم‌اعتبار اصلاً منتشر نمی‌شود.
مطالب آموزشی/نظری (guide/opinion) به تأیید چندمنبعی نیاز ندارند.
ورودی q:clusters → خروجی q:scored
"""
from __future__ import annotations

import re
import time

from .pure import importance_score
from .writer import classify_item, decide_publication

# فیلتر حذف اخبار غیرمرتبط با فناوری (هواشناسی، جاده‌کشی، کاروان‌سرا، کشاورزی، ورزشی، تبلیغات مناسبتی)
_OFF_TOPIC_RE = re.compile(
    r"هواشناسی|احتمال بارش|رعدوبرق|بارانی|برف و باران|آلودگی هوا|شاخص کیفیت هوا"
    r"|خط\u200c?کشی.*کیلومتر|کاروان\u200c?سرا|\bcaravan\b|\bmotorhome\b|ضایعات توت\u200c?فرنگی"
    r"|قیمت مرغ|قیمت گوشت|قیمت تخم\u200c?مرغ|\bholidaydecor\b|haunted castle",
    re.I,
)

# کلیدواژه‌های فناوری برای منابع عمومی/دولتی تا اطلاعیه‌های غیرفناوری وارد خط لوله نشوند
_TECH_SIGNAL_RE = re.compile(
    r"\b(ai|artificial intelligence|llm|gpt|openai|google|apple|microsoft|meta|nvidia|amd|intel|tsmc"
    r"|chip|semiconductor|cyber|security|hack|malware|ransomware|privacy|data|cloud|quantum|robot"
    r"|software|hardware|linux|windows|android|ios|iphone|galaxy|pixel|macbook|gpu|cpu|ram|ssd"
    r"|browser|chrome|firefox|api|open[- ]?source|github|developer|code|coding|algorithm|satellite"
    r"|nasa|spacex|tech|digital|crypto|blockchain|5g|6g|wifi|telecom|internet|app|gaming|playstation|xbox|steam)\b"
    r"|هوش مصنوعی|تراشه|پردازنده|نرم\u200c?افزار|سخت\u200c?افزار|امنیت سایبری|هک|باگ|بدافزار|گوشی|موبایل"
    r"|آیفون|سامسونگ|شیائومی|اندروید|ویندوز|لینوکس|اینترنت|فناوری|تکنولوژی|ربات|کوانتوم|ماهواره|فضا"
    r"|کارت گرافیک|لپ\u200c?تاپ|اپلیکیشن|برنامه\u200c?نویس|متن\u200c?باز|گوگل|اپل|مایکروسافت|انویدیا",
    re.I,
)

_BROAD_SOURCES = frozenset({
    "GOV.UK", "WhiteHouse", "EU-Commission", "FTC", "NIST", "Zoomit", "Digiato",
})


def is_tech_relevant(title: str, text: str = "", source_name: str = "") -> bool:
    """آیا خبر واقعاً مرتبط با فناوری/دیجیتال/علم است و جزو اخبار غیرمرتبط (هواشناسی/عمرانی/...) نیست؟"""
    combined = f"{title or ''} {text or ''}"
    if _OFF_TOPIC_RE.search(combined):
        return False
    if source_name in _BROAD_SOURCES and not _TECH_SIGNAL_RE.search(combined):
        return False
    return True


def score_cluster(cluster: dict, engagement: float = 0.5,
                  topic_fit: float = 0.7) -> float:
    """امتیاز اهمیت یک خوشه."""
    lead = cluster["lead"]
    age_min = max(0.0, (time.time() - float(lead.get("published_at") or time.time())) / 60)
    return importance_score(
        credibility=int(lead.get("credibility", 5)),
        independent_sources=len({m[0] for m in cluster.get("members", [])}) or 1,
        age_minutes=age_min,
        topic_fit=topic_fit,
        engagement=engagement)


class Verifier:
    def __init__(self, queue_in, queue_out, min_score: float = 6.0):
        self.q_in = queue_in
        self.q_out = queue_out
        self.min_score = min_score

    async def handle(self, cluster: dict) -> dict | None:
        lead = cluster["lead"]
        if not is_tech_relevant(lead.get("title", ""), lead.get("text", ""),
                                lead.get("source_name", "")):
            return None
        age_min = max(0.0, (time.time() - float(lead.get("published_at") or time.time())) / 60)
        klass = classify_item(lead.get("title", ""), lead.get("text", ""))
        s = score_cluster(cluster)
        independent = len({m[0] for m in cluster.get("members", [])}) or 1
        cred = int(lead.get("credibility", 5))
        publish, breaking = decide_publication(
            s, independent, age_min, cred, content_class=klass)
        if not publish:
            return None
        out = dict(cluster)
        out.update({"score": round(s, 2), "breaking": breaking,
                    "content_class": klass})
        await self.q_out.push(out)
        return out

    async def run(self):
        from .infra import log
        while True:
            msg = await self.q_in.pop(timeout=5)
            if msg is None:
                continue
            try:
                res = await self.handle(msg)
                if res:
                    log.info(f"verify PASS score={res['score']} class={res['content_class']}")
                else:
                    lead = msg["lead"]
                    log.info("verify DROP "
                             f"score={score_cluster(msg):.1f} "
                             f"class={classify_item(lead.get('title',''), lead.get('text',''))} "
                             f"cred={lead.get('credibility')}")
            except Exception as e:
                log.error(f"verify fail: {e}")
