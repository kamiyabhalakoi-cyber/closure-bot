"""تست سریع موتور تشخیص خبر — بدون نیاز به اینترنت:

    python tests/check.py
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.extractor import extract  # noqa: E402

SAMPLES = [
    # ✅ باید خبر تعطیلی شناسایی شود
    ("تعطیلی کودکستان‌ها و غیرحضوری شدن مدارس ابتدایی مازندران در روز‌های شنبه و یکشنبه "
     "۱۴ و ۱۵ آذرماه، با هدف پیشگیری از گسترش ویروس آنفلوانزا اعلام شد.", True),
    ("به گزارش خبرنگار ما، مدارس استان البرز فردا به دلیل بارش برف و یخبندان در تمامی "
     "مقاطع تعطیل شد.", True),
    ("ستاد مدیریت بحران زنجان: آموزش حضوری در همه مدارس استان لغو و کلاس‌ها به صورت "
     "مجازی برگزار می‌شود.", True),
    ("مدارس مشهد و نیشابور فردا غیرحضوری شد", True),
    ("دانشگاه‌های آذربایجان غربی شنبه و یکشنبه تعطیل است", True),
    # ✅ خبر «دایر بودن» هم باید شناسایی شود
    ("مدارس مازندران فردا دایر است و تصمیمی مبنی بر تعطیلی گرفته نشده.", True),
    ("طبق اطلاعیه آموزش‌وپرورش، مدارس استان اردبیل از روز دوشنبه ۱۶ آذر به صورت حضوری "
     "دایر خواهند بود.", True),
    # ❌ نباید خبر تعطیلی شناخته شود
    ("فضای مجازی باید در چارچوب تعالیم اسلام مدیریت شود.", False),
    ("نخستین کنگره بین‌المللی شعر در خمین آغاز به کار کرد.", False),
    ("راه‌های ارتباطی آذربایجان شرقی لغزنده است و تردد جریان دارد.", False),
    ("قیمت دلار امروز در بازار تهران کاهش یافت.", False),
]


def main() -> int:
    ok = 0
    for text, expected in SAMPLES:
        item = extract(text, source="تست")
        got = item is not None
        status = "✅" if got == expected else "❌"
        if got == expected:
            ok += 1
        detail = ""
        if item is not None:
            from app.provinces import province_label
            detail = f" -> {item.kind} | {province_label(item.provinces)}"
        print(f"{status} ({'خبر' if got else 'خبر نیست'}، مورد انتظار: {'خبر' if expected else 'خبر نیست'}) "
              f"{text[:60]}…{detail}")
    print(f"\n{ok}/{len(SAMPLES)} تست موفق")
    return 0 if ok == len(SAMPLES) else 1


if __name__ == "__main__":
    raise SystemExit(main())
