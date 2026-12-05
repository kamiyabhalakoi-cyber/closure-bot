"""کارت‌های مدرن اینستاگرام ۱۴۰۵ — bold-grain / چت‌اسکرین / نوتیفیکیشن / بازی.
سایز: ۱۰۸۰×۱۳۵۰ (۴:۵ — فرمت غالب فید). RTL با شاخهٔ raqm."""
from __future__ import annotations

import os
import random

from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageOps

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONTS = os.path.join(ROOT, "assets", "fonts")


def _font(weight: str, size: int) -> ImageFont.FreeTypeFont:
    name = {"bold": "Vazirmatn-Bold", "black": "Vazirmatn-Black"}.get(weight, "Vazirmatn-Regular")
    return ImageFont.truetype(os.path.join(FONTS, f"{name}.ttf"), size)


def _rtl(text: str) -> str:
    try:
        import arabic_reshaper
        from PIL import features

        if features.check("raqm"):
            return text
        from bidi.algorithm import get_display

        return get_display(arabic_reshaper.reshape(text))
    except Exception:  # noqa: BLE001
        return text


def _wrap(draw, text, font, max_w):
    lines = []
    for para in text.split("\n"):
        cur = ""
        for w in para.split():
            t = (cur + " " + w).strip()
            if draw.textlength(t, font=font) <= max_w:
                cur = t
            else:
                if cur:
                    lines.append(cur)
                cur = w
        lines.append(cur)
    return [l for l in lines if l]


def _grain(img: Image.Image, amount: int = 12) -> Image.Image:
    noise = Image.effect_noise(img.size, 42).convert("L")
    return Image.composite(img, img.point(lambda p: max(0, p - amount)), noise.point(lambda p: 200 if p > 128 else 255))


def _dark_bg(w=1080, h=1350, color=(14, 16, 22)):
    img = Image.new("RGB", (w, h), color)
    return img


# ───────── قالب ۱: بولد-گرین (تایپوگرافی جسورانه) ─────────
def card_bold(title: str, body: str, accent=(255, 212, 0), handle="@akhbare_tatili_iran_news") -> Image.Image:
    img = _dark_bg()
    d = ImageDraw.Draw(img)
    f_hook = _font("black", 92)
    f_body = _font("bold", 52)

    y = 160
    hook_lines = _wrap(d, title, f_hook, 900)[:3]
    for i, ln in enumerate(hook_lines):
        w = d.textlength(ln, font=f_hook) + 60
        x0 = (1080 - w) / 2
        d.rounded_rectangle([x0, y - 62, x0 + w, y + 62], radius=22, fill=accent if i == 0 else (255, 255, 255))
        d.text((540, y), _rtl(ln), font=f_hook, fill=(10, 10, 10), anchor="mm")
        y += 150

    y += 60
    for ln in _wrap(d, body, f_body, 860)[:8]:
        d.text((540, y), _rtl(ln), font=f_body, fill=(235, 235, 235), anchor="mm")
        y += 84

    d.text((540, 1270), _rtl(handle), font=_font("bold", 36), fill=(120, 120, 120), anchor="mm")
    return _grain(img, 10)


# ───────── قالب ۲: چت‌اسکرین (اسکرین‌شات واقعی گوشی) ─────────
def card_chat(title_bar: str, bubbles: list[tuple[str, bool]], handle="@akhbare_tatili_iran_news") -> Image.Image:
    """bubbles: [(text, is_me)] — با نوار وضعیت، پروفایل، ساعت و تیک خوانده‌شده."""
    img = _dark_bg(color=(10, 12, 18))
    d = ImageDraw.Draw(img)

    # نوار وضعیت گوشی (واقعی)
    d.rectangle([0, 0, 1080, 64], fill=(16, 18, 28))
    d.text((60, 32), "۱۰:۳۰", font=_font("bold", 30), fill=(220, 220, 220), anchor="mm")
    for i, x in enumerate([905, 945, 985, 1025]):
        d.rounded_rectangle([x, 22 + i * 2, x + 22, 46 - i * 2], radius=4, fill=(200, 200, 200))
    d.rounded_rectangle([820, 20, 890, 48], radius=7, outline=(200, 200, 200), width=3)
    d.rectangle([892, 28, 898, 40], fill=(200, 200, 200))
    d.rectangle([824, 24, 862, 44], fill=(120, 220, 120))

    # هدر چت
    d.rectangle([0, 64, 1080, 186], fill=(22, 26, 38))
    d.ellipse([900, 84, 980, 164], fill=(70, 90, 130))
    d.text((940, 124), "م", font=_font("bold", 42), fill=(220, 225, 240), anchor="mm")
    d.text((870, 106), _rtl(title_bar), font=_font("bold", 42), fill=(235, 235, 235), anchor="rm")
    d.text((870, 152), _rtl("آخرین بازدید: اخیراً"), font=_font("regular", 28), fill=(150, 158, 180), anchor="rm")
    d.polygon([(60, 105), (88, 125), (60, 145)], fill=(150, 158, 180))

    y = 230
    f = _font("regular", 42)
    times = ["۱۰:۲۴", "۱۰:۲۵", "۱۰:۲۶", "۱۰:۲۷", "۱۰:۲۸", "۱۰:۳۱"]
    for bi, (text, is_me) in enumerate(bubbles):
        lines = _wrap(d, text, f, 540)
        bh = 30 + len(lines) * 60
        bw = max(200, max(d.textlength(l, font=f) for l in lines) + 70)
        if is_me:
            x0 = 1080 - 55 - bw
            fill, tcol = (37, 99, 235), (255, 255, 255)
        else:
            x0 = 55
            fill, tcol = (38, 42, 56), (228, 228, 228)
        d.rounded_rectangle([x0, y, x0 + bw, y + bh], radius=28, fill=fill)
        ty = y + 40
        for l in lines:
            d.text((x0 + bw / 2, ty), _rtl(l), font=f, fill=tcol, anchor="mm")
            ty += 60
        # ساعت + تیک
        tcol2 = (190, 205, 255) if is_me else (150, 158, 180)
        d.text((x0 + bw - 18, y + bh - 16), _rtl(times[bi % len(times)]), font=_font("regular", 24), fill=tcol2, anchor="rm")
        if is_me:
            for dx in (0, 22):
                d.line([(x0 + 22 + dx, y + bh - 22), (x0 + 32 + dx, y + bh - 12), (x0 + 52 + dx, y + bh - 34)],
                       fill=(190, 205, 255), width=5)
        y += bh + 24

    # نوار تایپ
    d.rounded_rectangle([55, y + 10, 1025, y + 92], radius=46, fill=(28, 32, 46))
    d.text((980, y + 51), _rtl("در حال نوشتن…"), font=_font("regular", 32), fill=(120, 128, 150), anchor="rm")
    return _grain(img, 6)


# ───────── قالب ۶: روی عکس واقعی (کلاژ استیکری) ─────────
def card_photo(title: str, sub: str, bg_path: str, accent=(255, 212, 0), handle="@akhbare_tatili_iran_news") -> Image.Image:
    img = Image.open(bg_path).convert("RGB")
    img = ImageOps.fit(img, (1080, 1350), Image.LANCZOS, centering=(0.5, 0.42))
    # تیره‌سازی ملایم
    dark = Image.new("RGB", (1080, 1350), (0, 0, 0))
    img = Image.blend(img, dark, 0.22)
    d = ImageDraw.Draw(img)

    # نوار چسب (کلاژ)
    for x, y0, ang in [(90, 210, -8), (860, 210, 8)]:
        d.polygon([(x, y0), (x + 200, y0 + 20), (x + 190, y0 + 75), (x - 10, y0 + 55)],
                  fill=(255, 255, 255, 90) if False else (225, 215, 180))

    # هوک: بلوک هایلایت نامنظم + متن با استروک (استیکری)
    f_hook = _font("black", 82)
    lines = _wrap(d, title, f_hook, 860)[:3]
    y = 330
    for ln in lines:
        w = d.textlength(ln, font=f_hook) + 56
        x0 = (1080 - w) / 2
        d.rounded_rectangle([x0, y - 58, x0 + w, y + 58], radius=10, fill=accent)
        d.text((540, y), _rtl(ln), font=f_hook, fill=(15, 15, 15), anchor="mm",
               stroke_width=0)
        y += 135

    if sub:
        f_sub = _font("bold", 52)
        for ln in _wrap(d, sub, f_sub, 820)[:4]:
            d.text((540, y + 46), _rtl(ln), font=f_sub, fill=(255, 255, 255), anchor="mm",
                   stroke_width=7, stroke_fill=(10, 10, 10))
            y += 92

    d.text((540, 1276), _rtl(handle), font=_font("bold", 34), fill=(255, 255, 255), anchor="mm",
           stroke_width=5, stroke_fill=(10, 10, 10))
    return _grain(img, 12)


# ───────── قالب ۳: نوتیفیکیشنی (لاک‌اسکرین) ─────────
def card_notif(headline: str, notifs: list[tuple[str, str, str]], handle="@akhbare_tatili_iran_news") -> Image.Image:
    """notifs: [(app, title, body)]"""
    img = _dark_bg(color=(18, 22, 40))
    d = ImageDraw.Draw(img)
    d.text((540, 170), _rtl(headline), font=_font("black", 76), fill=(255, 255, 255), anchor="mm")

    y = 300
    for app, title, body in notifs[:4]:
        d.rounded_rectangle([80, y, 1000, y + 190], radius=36, fill=(255, 255, 255, 25) if False else (40, 46, 70))
        d.rounded_rectangle([110, y + 30, 175, y + 95], radius=18, fill=(255, 212, 0) if "هشدار" in app or "اورژانس" in app else (58, 160, 255))
        d.text((200, y + 62), _rtl(title), font=_font("bold", 42), fill=(255, 255, 255), anchor="lm")
        d.text((1000, y + 62), _rtl(app), font=_font("regular", 32), fill=(170, 175, 200), anchor="rm")
        for i, ln in enumerate(_wrap(d, body, _font("regular", 38), 740)[:2]):
            d.text((200, y + 128 + i * 48), _rtl(ln), font=_font("regular", 38), fill=(210, 214, 230), anchor="lm")
        y += 215

    d.text((540, 1280), _rtl(handle), font=_font("bold", 32), fill=(110, 115, 140), anchor="mm")
    return _grain(img, 6)


# ───────── قالب ۴: بازی «این یا اون؟» ─────────
def card_game(q: str, a: str, b: str, handle="@akhbare_tatili_iran_news") -> Image.Image:
    img = _dark_bg()
    d = ImageDraw.Draw(img)
    d.text((540, 140), _rtl(q), font=_font("black", 72), fill=(255, 255, 255), anchor="mm")
    d.rounded_rectangle([70, 280, 525, 1150], radius=40, fill=(255, 107, 129))
    d.rounded_rectangle([555, 280, 1010, 1150], radius=40, fill=(58, 160, 255))
    d.text((297, 715), _rtl(a), font=_font("black", 64), fill=(255, 255, 255), anchor="mm")
    d.text((782, 715), _rtl(b), font=_font("black", 64), fill=(255, 255, 255), anchor="mm")
    d.ellipse([470, 645, 610, 785], fill=(14, 16, 22), outline=(255, 255, 255), width=6)
    d.text((540, 715), "VS", font=_font("black", 56), fill=(255, 255, 255), anchor="mm")
    d.text((540, 1260), _rtl("کدوم؟ 👇 کامنت بذار") + "  " + _rtl(handle),
           font=_font("bold", 38), fill=(190, 190, 190), anchor="mm")
    return _grain(img, 8)


# ───────── قالب ۵: تکست‌کلاب (مینیمال حسی) ─────────
def card_text(quote: str, sub: str = "", accent=(255, 212, 0), handle="@akhbare_tatili_iran_news") -> Image.Image:
    img = _dark_bg(color=(16, 16, 20))
    d = ImageDraw.Draw(img)
    d.rectangle([540 - 40, 240, 540 + 40, 248], fill=accent)  # خط بالا
    f_q = _font("bold", 64)
    lines = _wrap(d, quote, f_q, 820)[:6]
    y = 560 - (len(lines) - 1) * 52
    for ln in lines:
        d.text((540, y), _rtl(ln), font=f_q, fill=(240, 240, 240), anchor="mm")
        y += 104
    if sub:
        d.text((540, y + 60), _rtl(sub), font=_font("regular", 40), fill=(140, 140, 140), anchor="mm")
    d.text((540, 1270), _rtl(handle), font=_font("regular", 32), fill=(90, 90, 90), anchor="mm")
    return _grain(img, 6)


def render(item: dict, handle: str = "@akhbare_tatili_iran_news") -> Image.Image:
    fmt = item.get("format", "bold")
    if fmt == "chat":
        return card_chat(item.get("title_bar", "گفتگو"), item["bubbles"], handle)
    if fmt == "notif":
        return card_notif(item["title"], item["notifs"], handle)
    if fmt == "game":
        return card_game(item["title"], item["a"], item["b"], handle)
    if fmt == "text":
        return card_text(item["title"], item.get("body", ""), tuple(item.get("accent", [255, 212, 0])), handle)
    if fmt == "photo":
        return card_photo(item["title"], item.get("body", ""), item["bg"],
                          tuple(item.get("accent", [255, 212, 0])), handle)
    return card_bold(item["title"], item.get("body", ""), tuple(item.get("accent", [255, 212, 0])), handle)
