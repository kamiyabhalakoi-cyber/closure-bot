"""سازندهٔ کارت‌های تصویری خبر (PNG) — با فونت وزیرمتن، چیدمان RTL و گرادیان برند.

    make_card(title, province, source, time_str, chip_text, chip_color) -> bytes
"""
from __future__ import annotations

import os

from PIL import Image, ImageDraw, ImageFont

try:
    import arabic_reshaper
    from bidi.algorithm import get_display

    _RESHAPE = True
except Exception:  # noqa: BLE001
    _RESHAPE = False

try:
    from PIL import features

    _RAQM = bool(features.check("raqm"))
except Exception:  # noqa: BLE001
    _RAQM = False

ASSET_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "fonts")
LOGO_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "deploy", "logo.png")

W, H = 1280, 832
BRAND = "@Akhbareetatil_bot"

CHIP_COLORS = {
    "red": (230, 57, 70),
    "green": (42, 157, 143),
    "amber": (233, 168, 32),
    "blue": (41, 138, 207),
}


def _font(weight: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(os.path.join(ASSET_DIR, f"Vazirmatn-{weight}.ttf"), size)


def rtl(text: str) -> str:
    """اگر Pillow با Raqm ساخته شده باشد خودش شکل‌دهی/راست‌چینی می‌کند (متن خام).
    در غیر این صورت با arabic-reshaper + python-bidi متن را آمادهٔ رسم می‌کنیم."""
    if _RAQM or not _RESHAPE:
        return text
    return get_display(arabic_reshaper.reshape(text))


def _wrap(text: str, font: ImageFont.FreeTypeFont, max_w: int, max_lines: int = 4) -> list[str]:
    words = text.split()
    lines: list[str] = []
    cur = ""
    for w in words:
        cand = f"{cur} {w}".strip()
        if font.getlength(rtl(cand)) <= max_w:
            cur = cand
        else:
            if cur:
                lines.append(cur)
            cur = w
            if len(lines) >= max_lines:
                break
    if cur and len(lines) < max_lines:
        lines.append(cur)
    if len(lines) == max_lines and " ".join(words) != " ".join(lines):
        lines[-1] = lines[-1].rstrip("…") + "…"
    return lines


def _gradient(draw: ImageDraw.ImageDraw) -> None:
    top = (13, 27, 42)      # #0D1B2A
    bottom = (27, 38, 59)   # #1B263B
    for y in range(H):
        t = y / H
        c = tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
        draw.line([(0, y), (W, y)], fill=c)
    # دایره‌های تزئینی کم‌رنگ
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    od.ellipse((W - 340, -180, W + 120, 260), fill=(230, 57, 70, 26))
    od.ellipse((-160, H - 260, 220, H + 140), fill=(41, 138, 207, 22))
    return overlay


def make_card(
    title: str,
    province: str = "سراسر ایران",
    source: str = "",
    time_str: str = "",
    chip_text: str = "اطلاعیه",
    chip_color: str = "red",
    body: str = "",
) -> bytes:
    """کارت خبر را می‌سازد و بایت‌های PNG را برمی‌گرداند."""
    img = Image.new("RGB", (W, H))
    draw = ImageDraw.Draw(img)
    overlay = _gradient(draw)
    img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
    draw = ImageDraw.Draw(img)

    f_brand = _font("Bold", 34)
    f_chip = _font("Bold", 32)
    f_title = _font("Black", 58)
    f_meta = _font("Bold", 32)
    f_small = _font("Regular", 28)

    # نوار قرمز بالا
    draw.rectangle((0, 0, W, 12), fill=CHIP_COLORS["red"])

    # برند بالا-چپ
    draw.text((60, 40), rtl("اخبار تعطیلی ایران"), font=f_brand, fill=(255, 255, 255), anchor="la")

    # چیپ بالا-راست
    chip_w = f_chip.getlength(rtl(chip_text)) + 72
    cx = W - 60
    draw.rounded_rectangle((cx - chip_w, 38, cx, 96), radius=28,
                           fill=CHIP_COLORS.get(chip_color, CHIP_COLORS["red"]))
    draw.text((cx - chip_w / 2, 66), rtl(chip_text), font=f_chip,
              fill=(255, 255, 255), anchor="mm")

    # تیتر — RTL از راست
    title_lines = _wrap(title.strip() or "خبر جدید", f_title, W - 160, max_lines=4)
    y = 170
    for line in title_lines:
        draw.text((W - 80, y), rtl(line), font=f_title, fill=(255, 255, 255), anchor="ra")
        y += 82

    # خط جداکننده
    y += 14
    draw.line((80, y, W - 80, y), fill=(255, 255, 255, 60), width=2)

    # کارت متادیتا
    y += 30
    meta_h = 170 if body else 128
    draw.rounded_rectangle((80, y, W - 80, y + meta_h), radius=24, fill=(255, 255, 255, 18))
    my = y + 30
    draw.text((W - 116, my), rtl(f"استان: {province}"), font=f_meta,
              fill=(255, 214, 102), anchor="ra")
    my += 52
    left_bits = []
    if time_str:
        left_bits.append(time_str)
    if source:
        left_bits.append(source)
    if left_bits:
        draw.text((W - 116, my), rtl("  |  ".join(left_bits)), font=f_small,
                  fill=(200, 210, 225), anchor="ra")
    if body:
        my += 46
        excerpt = _wrap(body.strip(), f_small, W - 260, max_lines=1)
        if excerpt:
            draw.text((W - 116, my), rtl(excerpt[0]), font=f_small,
                      fill=(178, 190, 210), anchor="ra")

    # فوتر: لوگو + برند
    fy = H - 130
    draw.line((80, fy, W - 80, fy), fill=(255, 255, 255), width=1)
    try:
        logo = Image.open(LOGO_PATH).convert("RGBA").resize((92, 92))
        img.paste(logo, (W - 172, fy + 18), logo)
    except Exception:  # noqa: BLE001
        draw.ellipse((W - 172, fy + 18, W - 80, fy + 110), fill=CHIP_COLORS["red"])
    draw.text((W - 192, fy + 42), rtl("اخبار تعطیلی ایران"), font=f_meta,
              fill=(255, 255, 255), anchor="ra")
    draw.text((W - 192, fy + 90), rtl("اعلان لحظه‌ای تعطیلی مدارس و دانشگاه‌ها"),
              font=f_small, fill=(170, 182, 200), anchor="ra")
    draw.text((80, fy + 62), BRAND, font=f_small, fill=(120, 140, 170), anchor="lm")

    import io

    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def make_welcome_card(name: str = "") -> bytes:
    """کارت خوش‌آمد برای /start."""
    return make_card(
        title=f"سلام {name}! به ربات اخبار تعطیلی ایران خوش آمدی"
        if name else "به ربات اخبار تعطیلی ایران خوش آمدی",
        province="سراسر ایران",
        source="عضویت فعال شد",
        time_str="",
        chip_text="خوش‌آمد",
        chip_color="blue",
        body="اعلان لحظه‌به‌لحظه تعطیلی مدارس، دانشگاه‌ها و ادارات",
    )
