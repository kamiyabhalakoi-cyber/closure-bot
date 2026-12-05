"""سازندهٔ ریلز کاینتیک (۱۰۸۰×۱۹۲۰) — متن متحرک، برش‌های سریع، گرین، لوپ‌پذیر.
ساختار ترند ۱۴۰۵: هوک ۲-۳ ثانیه → بدنه ۱-۱.۵ ثانیه‌ای → CTA. خروجی MP4 (ffmpeg)."""
from __future__ import annotations

import os
import shutil
import subprocess

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONTS = os.path.join(ROOT, "assets", "fonts")
W, H, FPS = 1080, 1920, 24

FFMPEG = os.environ.get("FFMPEG_BIN") or shutil.which("ffmpeg") or "/home/user/ffmpeg-static/ffmpeg" or os.path.expanduser(
    "~/.cache/ms-playwright/ffmpeg-1011/ffmpeg-linux")


def _font(weight: str, size: int):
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


def _wrap(d, text, font, max_w):
    out = []
    for para in text.split("\n"):
        cur = ""
        for w in para.split():
            t = (cur + " " + w).strip()
            if d.textlength(t, font=font) <= max_w:
                cur = t
            else:
                if cur:
                    out.append(cur)
                cur = w
        out.append(cur)
    return [l for l in out if l]


def _scene_frame(text: str, accent=(255, 212, 0), big=False, bg=(12, 14, 22)) -> Image.Image:
    img = Image.new("RGB", (W, H), bg)
    d = ImageDraw.Draw(img)
    f = _font("black", 110 if big else 84)
    lines = _wrap(d, text, f, 880)[:6]
    y = H / 2 - (len(lines) - 1) * 70
    for ln in lines:
        wd = d.textlength(ln, font=f) + 80
        if big:
            x0 = (W - wd) / 2
            d.rounded_rectangle([x0, y - 75, x0 + wd, y + 75], radius=26, fill=accent)
            d.text((W / 2, y), _rtl(ln), font=f, fill=(10, 10, 10), anchor="mm")
        else:
            d.text((W / 2, y), _rtl(ln), font=f, fill=(245, 245, 245), anchor="mm")
        y += 140
    return img


def make_reel(scenes: list[dict], out: str = "ig_reel.mp4", audio: str | None = None) -> str:
    """scenes: [{text, sec, accent?, big?, bg?}] — حداقل ۲، حداکثر ۶ صحنه."""
    tmp = out + ".frames"
    os.makedirs(tmp, exist_ok=True)
    idx = 0
    for si, sc in enumerate(scenes):
        base = _scene_frame(sc["text"], tuple(sc.get("accent", [255, 212, 0])),
                            sc.get("big", si == 0), tuple(sc.get("bg", [12, 14, 22])))
        n = max(6, int(sc.get("sec", 1.2) * FPS))
        for f in range(n):
            t = f / max(n - 1, 1)
            scale = 1.10 - 0.10 * min(t * 2.2, 1.0)   # زوم‌آوت سریع در ثانیهٔ اول
            nw, nh = int(W * scale), int(H * scale)
            frame = base.resize((nw, nh), Image.BILINEAR).crop(
                ((nw - W) // 2, (nh - H) // 2, (nw - W) // 2 + W, (nh - H) // 2 + H))
            if f < 2:  # فلش ورود
                frame = frame.point(lambda p: min(255, p + 60))
            frame.save(os.path.join(tmp, f"f{idx:05d}.jpg"), quality=88)
            idx += 1

    cmd = [FFMPEG, "-y", "-framerate", str(FPS), "-i", os.path.join(tmp, "f%05d.jpg")]
    if audio and os.path.exists(audio):
        cmd += ["-i", audio, "-c:a", "aac", "-shortest"]
    cmd += ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart", out]
    subprocess.run(cmd, check=True, capture_output=True)
    shutil.rmtree(tmp, ignore_errors=True)
    return out
