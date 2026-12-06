# -*- coding: utf-8 -*-
"""④ موتور تایتل‌زن — ۸ کاندید، امتیاز «قلاب + وضوح + صداقت»، اعتبارسنج سخت.

قانون: هیچ عنوان جایگزینی نیست (نه قالب «یک خبر مهم دیگر…»، نه کپی عنوان انگلیسی).
اگر بعد از ۳ بازتولید هیچ عنوان معتبری ساخته نشد، خبر منتشر نمی‌شود و در لاگ ثبت می‌شود.
ورودی q:scored → خروجی q:titled
"""
from __future__ import annotations

import re
from pathlib import Path

import yaml

from .localize import translate_fa
from .writer import (MAX_LEN, clip_clause, colloquialize, pick_valid_title,
                     strip_html, topic_emoji, validate_title)

LLM_SYSTEM = (
    "تو سردبیر ارشد تیتر در رسانهٔ مدرن تکنولوژی «تک‌نیوز» هستی. تیترهایت تیز، "
    "کوبنده، کنجکاوی‌برانگیز و به فارسیِ محاوره‌ایِ شیک هستند (نه خشکِ اداری و نه زردِ دروغین).")

LLM_PROMPT = """۸ عنوان فارسیِ اختصاصی، تیز و قلاب‌دار برای این خبر بنویس (هر کدام در یک خط، بدون شماره).

قوانین طلایی:
- طول ایده‌آل: بین ۲۵ تا ۵۸ کاراکتر (حداکثر مطلق ۶۵ کاراکتر تا هرگز بریده نشود)
- فارسیِ روان و محاوره‌ایِ شیک؛ حروف لاتین فقط برای نام برند/مدل (حداکثر ۲۵٪ تیتر)
- حتماً جملهٔ کاملِ فعلی باشد (با فعل فارسی مثل «می‌کنه»، «رسید»، «شد»، «داره» یا علامت سؤال «؟» تمام شود)
- ایموجی دقیقِ مرتبط با موضوع در ابتدای تیتر (🔋 باتری، 🤖 هوش مصنوعی، 🛡 امنیت، 📱 موبایل، 🎮 گیم، 💻 سخت‌افزار)
- ۴ الگوی پیشنهادی: ۱) عددِ واقعی + پیامد ملموس  ۲) سؤالِ کنجکاوی‌برانگیزِ راستگو  ۳) «چرا این تغییر مهمه؟»  ۴) تقابل یا رکورد واقعی
- قفل واقعیت: هر عدد و نام فقط از این واقعیات: {facts}
- ممنوع: کپی خام عنوان انگلیسی، عبارت‌های متا مثل «کاراکتر خبر» یا «خبر تازه»، و کلمات زرد («شوکه‌کننده»/«باورنکردنی»)

نمونه‌های تراز اول (فقط برای حسِ لحن و ضرباهنگ):
🔋 قانون ۲۰-۸۰؛ رازی که باتری گوشی‌ات رو سال‌ها سالم نگه می‌داره
🛡 حفرهٔ خطرناک در کروم پیدا شد؛ چرا باید همین الان آپدیتش کنی؟
🤖 جهش ۳ برابری تراشهٔ جدید Nvidia؛ بازی هوش مصنوعی عوض می‌شه؟

خبر: {title}
{body}
"""


class TitleStyle:
    """تنظیمات قابل ویرایش از config/style_guide.yaml."""

    def __init__(self, tone: str = "پرانرژی و صادق", min_len: int = 15,
                 max_len: int = 70, candidates: int = 8,
                 regenerations: int = 3):
        self.tone, self.min_len, self.max_len = tone, min_len, max_len
        self.candidates, self.regenerations = candidates, regenerations


def load_style(path: str = "config/style_guide.yaml") -> TitleStyle:
    try:
        d = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    except Exception:
        return TitleStyle()
    t = d.get("title", {}) or {}
    return TitleStyle(
        tone=d.get("tone", "پرانرژی و صادق"),
        min_len=int(t.get("min_len", 15)), max_len=int(t.get("max_len", 70)),
        candidates=int(t.get("candidates", 8)),
        regenerations=int(t.get("regenerations", 3)))


# ------------------------------------------------------------------ تولید کاندید
def _core(fa_title: str) -> str:
    """هستهٔ خبر: حذف پسوندهای منبعی و پرانتزها."""
    t = re.sub(r"\s*[|–—-]\s*(TechCrunch|The Verge|Wired|Engadget|Ars Technica|MIT.*|NIST|زومیت|دیجیاتو)\s*$",
               "", fa_title, flags=re.I)
    t = re.sub(r"\(.*?\)", "", t)
    return re.sub(r"\s{2,}", " ", t).strip(" ،؛:-.")


def build_frame_candidates(fa_title: str, fa_hook: str, text: str,
                           offset: int = 0) -> list:
    """۸ کاندیدِ فارسی از چارچوب‌های ترکیبیِ محتوامحور (بدون قالب‌های کلیشه‌ای)."""
    em = topic_emoji(fa_title + " " + text)
    core = colloquialize(_core(fa_title))
    stmt = clip_clause(core, 52)
    stmt_q = stmt.rstrip("؟")
    hook = clip_clause(colloquialize(strip_hook(fa_hook)), 40)
    num = re.search(r"[0-9\u06F0-\u06F9][0-9\u06F0-\u06F9\-–/٪%]*[^\s،؛]{0,6}",
                    stmt)
    num_unit = num.group(0).strip("،؛") if num else ""
    rest = stmt.replace(num_unit, "", 1).strip(" ،؛-") if num_unit else stmt
    frames = [
        f"{em} {stmt}",
        f"{em} {stmt_q}؟",
        f"{em} چرا {stmt_q}؟",
        f"{em} {num_unit}؛ {clip_clause(rest, 46)}" if num_unit else f"{em} {hook}؛ {clip_clause(rest, 40)}",
        f"{em} {hook}",
        f"{em} {clip_clause(stmt_q, 40)}؛ {hook}",
        f"{em} {clip_clause(stmt_q, 44)}؛ یعنی چه؟",
        f"{em} {hook}؟ {clip_clause(stmt_q, 34)}",
    ]
    # چرخش بر اساس دورِ بازتولید تا کاندیدها تکراری نباشند
    k = offset % len(frames)
    frames = frames[k:] + frames[:k]
    return [f for f in frames if f]


def strip_hook(fa: str) -> str:
    return re.sub(r"\s*[.…]{1,3}$", "", (fa or "").strip())


async def generate_candidates(cluster: dict, llm=None, style: TitleStyle = None,
                              fa=None, offset: int = 0) -> list:
    """۸ کاندید: با LLM قوی، وگرنه چارچوب‌های ترکیبیِ معتبر."""
    style = style or TitleStyle()
    lead = cluster["lead"]
    clean_title = strip_html(lead.get("title", ""))
    clean_text = strip_html(lead.get("text", ""))
    if llm is not None and getattr(llm, "enabled", False):
        from .pure import extract_facts
        facts = extract_facts(clean_title + " " + clean_text)[:12]
        try:
            out = await llm.complete(
                LLM_SYSTEM,
                LLM_PROMPT.format(facts=facts, title=clean_title,
                                  body=clean_text[:500]),
                strength="strong")
            cands = [re.sub(r"^[«\"'\s]*[*_`~]*|[*_`~]+", "", l).strip()
                     for l in (out or "").splitlines() if l.strip()]
            cands = [re.sub(r"^[\d\-.)\s]+", "", c).strip() for c in cands]
            cands = [c for c in cands if c][: style.candidates]
            if cands:
                return cands
        except Exception:
            pass
    if fa is None:
        fa_title = await translate_fa(clean_title, llm)
        fa_hook = await translate_fa(
            (clean_text or clean_title).split(". ")[0], llm)
        fa = (fa_title, fa_hook)
    fa_title, fa_hook = fa
    return build_frame_candidates(fa_title, fa_hook, clean_text, offset)


# ------------------------------------------------------------------ چرخهٔ اعتبارسنج
async def make_title(cluster: dict, llm=None, style: TitleStyle = None) -> str | None:
    """۸ کاندید → اعتبارسنج → بهترین امتیاز؛ تا ۳ بازتولید؛ وگرنه None (خبر منتشر نمی‌شود)."""
    style = style or TitleStyle()
    lead = cluster["lead"]
    src_title = strip_html(lead.get("title", ""))
    src_text = strip_html(src_title + " " + (lead.get("text", "") or ""))
    fa_title = await translate_fa(src_title, llm)
    fa_hook = await translate_fa(src_text.split(". ")[0], llm)
    rejects = []
    for attempt in range(1 + style.regenerations):     # تولید + ۳ بازتولید
        cands = await generate_candidates(
            cluster, llm, style, fa=(fa_title, fa_hook), offset=attempt * 2)
        for c in cands:
            ok, reason = validate_title(c, src_title)
            if not ok:
                rejects.append(f"{c[:30]}→{reason}")
        best = pick_valid_title(cands, src_title, src_text)
        if best:
            return best
    cluster["title_rejects"] = rejects[:12]
    return None


class TitleEngine:
    def __init__(self, queue_in, queue_out, llm=None, style: TitleStyle = None):
        self.q_in = queue_in
        self.q_out = queue_out
        self.llm = llm
        self.style = style or TitleStyle()

    async def handle(self, msg: dict) -> dict | None:
        t = await make_title(msg, self.llm, self.style)
        if t is None:
            return None                      # ← بدون عنوان جایگزین: خبر منتشر نمی‌شود
        msg["post_title"] = t
        await self.q_out.push(msg)
        return msg

    async def run(self):
        from .infra import log
        while True:
            msg = await self.q_in.pop(timeout=5)
            if msg is None:
                continue
            try:
                res = await self.handle(msg)
                if res:
                    log.info(f"title ok: {res['post_title'][:60]}")
                else:
                    log.warning(
                        "title DROP: no valid title after "
                        f"{1 + self.style.regenerations} rounds — "
                        f"rejects={msg.get('title_rejects', [])[:3]}")
            except Exception as e:
                log.error(f"title fail: {e}")
