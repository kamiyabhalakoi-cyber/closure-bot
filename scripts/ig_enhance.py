# -*- coding: utf-8 -*-
"""ig_enhance — افزایش کیفیت + ادیت فیلمی «انسانی» روی عکس واقعی (بدون متن/تگ)."""
from PIL import Image, ImageOps, ImageFilter, ImageEnhance


def enhance(src: str, out: str, size=(1080, 1350), centering=(0.5, 0.42)) -> str:
    img = Image.open(src).convert("RGB")
    # ۱) کراپ + بزرگ‌نمایی نرم
    img = ImageOps.fit(img, size, Image.LANCZOS, centering=centering)
    # ۲) شارپ هوشمند (نه اور‌شارپ)
    img = img.filter(ImageFilter.UnsharpMask(radius=1.6, percent=70, threshold=3))
    # ۳) گرید فیلمی: مشکی‌های محو + سایه گرم
    r, g, b = img.split()
    r = r.point(lambda x: min(255, int(x * 0.93 + 11)))
    g = g.point(lambda x: min(255, int(x * 0.93 + 9)))
    b = b.point(lambda x: min(255, int(x * 0.93 + 6)))
    img = Image.merge("RGB", (r, g, b))
    img = ImageEnhance.Contrast(img).enhance(1.07)
    img = ImageEnhance.Color(img).enhance(1.08)
    # ۴) وینیت ملایم (لبه‌ها کمی تیره)
    vig = Image.radial_gradient("L").resize(size).point(lambda x: int(x * 0.34))
    img = Image.composite(Image.new("RGB", size, (0, 0, 0)), img, vig)
    # ۵) گرین فیلم ریز (ترفند طبیعی‌شدن)
    noise = Image.effect_noise(size, 9)
    img = Image.blend(img, Image.merge("RGB", (noise, noise, noise)), 0.055)
    img.save(out, quality=95)
    return out


if __name__ == "__main__":
    import sys
    print(enhance(sys.argv[1], sys.argv[2]))
