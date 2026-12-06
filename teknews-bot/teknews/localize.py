# -*- coding: utf-8 -*-
"""⑥/۵ موتور بازنویسی و بومی‌سازی — نه ترجمهٔ تحت‌اللفظی، بلکه بازنویسی
روزنامه‌نگارانه: جملهٔ قلاب، ۲ تا ۳ نکتهٔ اصلی با ایموجی، جمع‌بندی کوتاه یا سؤال.
حداکثر ۵۰۰ کاراکتر، فارسی روان محاوره‌ایِ مؤدبانه، بدون URL و بدون «منبع».
ورودی q:titled → خروجی q:localized
"""
from __future__ import annotations

import re

from .writer import (POST_MAX_CHARS, clip_clause, colloquialize, hashtags_for,
                     strip_cliches, strip_html, strip_urls, topic_emoji)

TECH_TERMS = {
    "machine learning": "یادگیری ماشین", "deep learning": "یادگیری عمیق",
    "neural network": "شبکهٔ عصبی", "large language model": "مدل زبانی بزرگ",
    "open source": "متن‌باز", "startup": "استارتاپ", "funding": "سرمایه‌گذاری",
}

WRITER_SYSTEM = (
    "تو روزنامه‌نگار باتجربهٔ تکنولوژی در کانال «تک‌نیوز» هستی. مثل آدم می‌نویسی، "
    "نه مثل مترجم ماشینی. فقط متن نهایی خبر را خروجی بده (بدون پیشوند «بازنویسی خبر:» و بدون ستاره یا مارک‌داون).")

WRITER_PROMPT = """این خبر را به فارسی طبیعی و روزنامه‌نگارانه بازنویسی کن (ترجمهٔ تحت‌اللفظی و ترکیب‌های مصنوعی مثل «قلب‌دستگاه» یا «بنده‌بند» ممنوع):

ساختار: جملهٔ قلاب جذاب | ۲ تا ۳ نکتهٔ اصلی، هر کدام در یک خط با ایموجی مرتبط | یک جمع‌بندی کوتاه یا سؤال طبیعی
- فارسی روان، طبیعی و محاوره‌ایِ مؤدبانه؛ حداکثر ۴۸۰ کاراکتر
- بدون هیچ علامت مارک‌داون (ستاره ** یا * یا _) و بدون پیشوند متا («بازنویسی خبر:»)
- بدون کلیشه‌های ترجمه («به نظر می‌رسد»، «در اینجا»، «به طور کامل») و بدون کلمات انگلیسیِ غیربرند
- بدون هیچ لینک، URL، نام منبع یا HTML؛ تگ‌ها/ویژگی‌های href را هرگز در خروجی نیاور
- پسوندهای منبع مثل «The post … appeared first on …» را حذف کن
- هر عدد و ادعا باید دقیقاً از خود خبر باشد (قفل واقعیت)

خبر:
{title}
{body}
"""

_WRAP_POOL = [
    "نظر تو چیه؟",
    "تو تجربهٔ مشابه داشتی؟",
    "به نظرت ارزش پیگیری داره؟",
    "اگر سؤالی داری بپرس.",
]


def _is_fa(text: str) -> bool:
    return len(re.findall(r"[\u0600-\u06FF]", text)) > len(text) * 0.2


async def translate_fa(text: str, llm=None) -> str:
    """ترجمهٔ طبیعی فارسی — LLM قوی، سپس DeepL، سپس MyMemory، سپس متن خام."""
    text = strip_html(text)
    if not text:
        return ""
    if _is_fa(text):
        return text                     # از اول فارسی است
    if llm is not None and getattr(llm, "enabled", False):
        out = await llm.complete(
            "مترجم حرفه‌ای انگلیسی→فارسی هستی. طبیعی ترجمه کن. هیچ واژهٔ انگلیسی را "
            "بدون ترجمه رها نکن؛ فقط نام برند/محصول (iPhone، OpenAI) بماند. اصطلاح "
            "فنی را فارسی بنویس و انگلیسی‌اش را در پرانتز بیاور (مثلاً جلسهٔ استماع (hearing)).",
            text[:1500], strength="strong")
        if out and _is_fa(out):
            return out
    try:                                # fallback ۱: DeepL (کیفیت عالی فارسی — کلید :fx = api-free)
        import os
        import httpx
        from .budget import spend
        key = os.environ.get("DEEPL_API_KEY", "").strip()
        # سقف ۴۵۰هزار کاراکتر/ماه (زیر سهمیهٔ ۵۰۰هزاری پلن رایگان)
        if key and spend("deepl", 450000, "month", n=len(text)):
            host = "api-free.deepl.com" if key.endswith(":fx") else "api.deepl.com"
            async with httpx.AsyncClient(timeout=20) as c:
                r = await c.post(
                    f"https://{host}/v2/translate",
                    headers={"Authorization": f"DeepL-Auth-Key {key}"},
                    data={"text": text[:5000], "target_lang": "FA"})
                r.raise_for_status()
                out = "".join(t.get("text", "")
                              for t in r.json().get("translations", []))
            if out and _is_fa(out):
                return out
    except Exception:
        pass
        # fallback ۲: MyMemory (تکه‌تکه برای کیفیت بهتر)
        chunks = [text[i:i + 450] for i in range(0, min(len(text), 1350), 450)]
        outs = []
        async with httpx.AsyncClient(timeout=20) as c:
            for ch in chunks:
                r = await c.get("https://api.mymemory.translated.net/get",
                                params={"q": ch, "langpair": "en|fa"})
                t = (r.json().get("responseData", {}) or {}).get("translatedText", "")
                if not t or "MYMEMORY" in t.upper():
                    outs = []
                    break
                outs.append(t)
        out = " ".join(outs)
        if out and _is_fa(out):
            return out
    except Exception:
        pass
    return text


def keep_tech_terms(text: str) -> str:
    """حفظ اصطلاحات فنی: معادل فارسی + اصل در پرانتز برای موارد کلیدی."""
    for en, fa in TECH_TERMS.items():
        if en in text.lower() and fa not in text:
            text = re.sub(re.escape(en), f"{fa} ({en})", text, flags=re.I)
    return text


def split_sentences(text: str) -> list:
    parts = re.split(r"(?<=[.!؟?])\s+|\n+", text)
    return [p.strip(" \t\"'“”") for p in parts if len(p.strip()) > 8]


def sanitize_body(text: str) -> str:
    """بدون URL/منبع/کلیشه/الفبای بیگانه/مارک‌داون خام/پیشوند متا — برای هر دو مسیر LLM و غیر LLM."""
    from .writer import strip_foreign
    t = strip_cliches(strip_urls(strip_foreign(strip_html(text or ""))))
    # حذف پیشوندهای متای LLM مثل «بازنویسی خبر:» یا «متن نهایی:»
    t = re.sub(r"^\s*(?:بازنویسی\s*خبر|متن\s*خبر|خلاصه\s*خبر|پست\s*نهایی|متن\s*بازنویسی\u200c?شده)\s*[:：\-–—]\s*", "", t)
    # حذف ستاره‌ها و علامت‌های مارک‌داون خام (چون تلگرام در حالت HTML است و ** را خام نشان می‌دهد)
    t = re.sub(r"[*_`~]+", "", t)
    return t.strip()


def _has_mixed_word(text: str) -> bool:
    """آیا واژه‌ای در متن هست که حروف فارسی و لاتین بدون فاصله به هم چسبیده باشند (مثل کazinوهای یا اEMU)؟"""
    return bool(re.search(r"[\u0600-\u06FF][A-Za-z]|[A-Za-z][\u0600-\u06FF]", text or ""))


async def enrich_with_tavily(title: str, body: str, enabled: bool = True) -> str:
    """اگر متن خبر کوتاه/یک‌خطی است (<۱۴۰ کاراکتر)، با Tavily متن کامل‌تر همان خبر را از وب می‌گیرد."""
    import os
    raw = strip_html(body or "").strip()
    if not enabled or len(raw) >= 140 or not title:
        return raw
    key = os.environ.get("TAVILY_API_KEY", "").strip()
    if not key:
        return raw
    from .budget import spend
    if not spend("tavily", 25, "day"):    # سقف ۲۵/روز (~۷۵۰/ماه زیر سهمیهٔ ۱۰۰۰تایی)
        return raw
    try:
        import httpx
        async with httpx.AsyncClient(timeout=15) as c:
            r = await c.post(
                "https://api.tavily.com/search",
                json={"api_key": key, "query": title[:140],
                      "search_depth": "basic", "max_results": 2})
            r.raise_for_status()
            snippets = [
                (it.get("content") or "").strip()
                for it in (r.json().get("results") or [])
                if (it.get("content") or "").strip()
            ]
            if snippets:
                return (raw + "\n" + " ".join(snippets)).strip()[:1200]
    except Exception:
        pass
    return raw


async def rewrite_body(job: dict, llm=None) -> str:
    """بازنویسی روزنامه‌نگارانهٔ متن پست (≤۵۰۰ کاراکتر)."""
    lead = job["lead"]
    clean_title = strip_html(lead.get("title", ""))
    source_body = strip_html(lead.get("text", "") or clean_title) or clean_title
    src = await enrich_with_tavily(
        clean_title, source_body,
        enabled=bool(llm and getattr(llm, "enabled", False)))
    src = strip_html(src)
    if llm is not None and getattr(llm, "enabled", False):
        try:
            out = await llm.complete(
                WRITER_SYSTEM,
                WRITER_PROMPT.format(title=clean_title, body=src[:900]),
                strength="strong")
            body = sanitize_body(out or "")
            if 40 <= len(body) <= POST_MAX_CHARS and not _has_mixed_word(body):
                return body
        except Exception:
            pass
    # بازنویسی ساختاری بدون LLM: ترجمه → پاک‌سازی کلیشه → محاوره‌ای → ساختار پست
    fa = colloquialize(sanitize_body(await translate_fa(src, llm)))
    if not _is_fa(fa):
        return ""                       # ترجمه نرسید → متن نداریم (پست خراب نمی‌شود)
    sents = split_sentences(fa)
    em = topic_emoji(job.get("post_title", "") + " " + lead["title"])
    clauses = []                            # بندهای مستقل برای نکته‌ها
    for s in sents:
        for c in re.split(r"[،,؛;]|\s+(?:but|and)\s+", s):
            c = c.strip()
            if len(c) > 10 and c not in clauses:
                clauses.append(c)
    if not clauses:
        clauses = [job.get("post_title", "")]
    hook = clip_clause(clauses[0], 120)     # جملهٔ قلاب
    points = [clip_clause(c, 92) for c in clauses[1:4]]   # ۲ تا ۳ نکتهٔ اصلی
    point_em = [em, "✨", "📌"]
    body = hook
    for i, p in enumerate(points):
        body += f"\n\n{point_em[i % 3]} {p}"
    wrap = _WRAP_POOL[hash(job.get("cluster_id", "")) % len(_WRAP_POOL)]
    body += f"\n\n{wrap}"
    if len(body) > POST_MAX_CHARS:              # کوتاه‌سازی بدون بریدگی
        body = clip_clause(hook, 110)
        for i, p in enumerate(points[:2]):
            body += f"\n\n{point_em[i % 3]} {clip_clause(p, 80)}"
    return body[:POST_MAX_CHARS].rstrip()


async def localize(job: dict, llm=None) -> dict:
    """متن نهایی پست + هشتگ‌ها؛ بدون «منبع» و بدون برچسب «تأییدنشده»."""
    body = await rewrite_body(job, llm)
    job["summary"] = keep_tech_terms(body)
    job.setdefault("post_title", job["lead"]["title"])
    job["hashtags"] = hashtags_for(job.get("post_title", "") + " " + job["lead"]["title"])
    return job


class LocalizeEngine:
    def __init__(self, queue_in, queue_out, llm=None):
        self.q_in, self.q_out, self.llm = queue_in, queue_out, llm

    async def run(self):
        from .infra import log
        while True:
            msg = await self.q_in.pop(timeout=5)
            if msg is None:
                continue
            try:
                out = await localize(msg, self.llm)
                if not out.get("summary"):
                    log.warning(f"localize DROP: ترجمه نرسید ({msg.get('cluster_id')})")
                    continue
                await self.q_out.push(out)
                log.info("localized ok")
            except Exception as e:
                log.error(f"localize fail: {e}")
