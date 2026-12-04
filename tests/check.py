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


TME_FIXTURE = (
    '<div class="tgme_widget_message_wrap"><div class="tgme_widget_message_text js-message_text">'
    'مدارس استان یزد شنبه غیرحضوری شد<br>جزئیات بیشتر</div>'
    '<a class="tgme_widget_message_date" href="https://t.me/tatili_madars/1234"></a></div>'
    '<div class="tgme_widget_message_wrap"><div class="tgme_widget_message_text">'
    'قیمت دلار امروز ثابت ماند</div></div>'
    '<div class="tgme_widget_message_wrap"><div class="tgme_widget_message_text"></div></div>'
)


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
    from app.tme_watcher import parse_tme_preview, strip_tags

    posts = parse_tme_preview(TME_FIXTURE)
    extra = [
        (len(posts) == 2, "parse_tme_preview: تعداد پیام‌ها"),
        (bool(posts) and posts[0]["url"] == "https://t.me/tatili_madars/1234"
         and "غیرحضوری" in posts[0]["text"], "parse_tme_preview: متن و لینک"),
        (strip_tags("سلام<br>دنیا &amp; تست") == "سلام\nدنیا & تست", "strip_tags"),
    ]

    # --- کارت تصویری + قالب غنی + زمان نسبی ---
    from datetime import datetime as _dt
    from zoneinfo import ZoneInfo as _ZI

    from app import cardgen
    from app.broadcaster import format_news, news_chip, rel_time_fa

    sample = extract("خبر فوری: مدارس استان تهران فردا به علت بارش برف تعطیل شد.",
                     source="تست", title="تعطیلی مدارس تهران")
    fn_text = format_news(sample) if sample else ""
    png = cardgen.make_card(title="تعطیلی مدارس تهران", province="تهران",
                            chip_text="فوری", chip_color="red")
    extra += [
        (bool(sample) and sample.kind == "closure", "extract: نمونهٔ کارت"),
        ("فوری" in news_chip(sample)[1] if sample else False, "news_chip: تشخیص فوری"),
        ("<blockquote expandable>" in fn_text and "📍" in fn_text
         and "@Akhbareetatil_bot" in fn_text, "format_news: چیپ/نقل‌قول/فوتر"),
        ("پیش" in rel_time_fa(_dt(2020, 1, 1, tzinfo=_ZI("Asia/Tehran")).isoformat()),
         "rel_time_fa: زمان نسبی"),
        (png[:8] == b"\x89PNG\r\n\x1a\n" and len(png) > 10000, "cardgen: خروجی PNG"),
    ]

    # --- شهر + دسته‌بندی + وضعیت ---
    from app.digest import build_status
    from app.extractor import classify_reliability, detect_category
    from app.geo import detect_province_by_location
    from app.provinces import CITY_TO_PROVINCE, detect_cities

    fake_rows = [
        {"provinces": "tehran", "text": "فردا مدارس تهران تعطیل است", "kind": "closure", "title": "تعطیلی مدارس تهران"},
    ]
    st = build_status(fake_rows, {"tehran"}, set())
    extra += [
        (detect_category("فردا مدارس مشهد تعطیل است") == "madrasa"
         and detect_category("دانشگاه شیراز غیرحضوری شد") == "daneshgah"
         and detect_category("ادارات خوزستان فردا تعطیل") == "edari", "detect_category"),
        (any(c == "نیشابور" for c, _p in detect_cities("مدارس نیشابور فردا تعطیل است")),
         "detect_cities: تشخیص شهر"),
        (CITY_TO_PROVINCE.get("کرج") == "alborz", "CITY_TO_PROVINCE: نقشهٔ شهر"),
        ("تعطیلی مدارس تهران" in st and "🔴" in st, "build_status: وضعیت فردا"),
        (classify_reliability("شایعه تعطیلی مدارس تهران در فضای مجازی") == "rumor",
         "reliability: شایعه"),
        (classify_reliability("تکذیب شایعه تعطیلی مدارس فارس") == "denied",
         "reliability: تکذیب"),
        (classify_reliability("استانداری تهران تعطیلی مدارس را تأیید کرد") == "confirmed",
         "reliability: تأیید رسمی"),
        (detect_province_by_location(35.69, 51.39) == "tehran", "geo: تشخیص تهران"),
        (detect_province_by_location(36.30, 59.60) == "khorasan_razavi", "geo: مشهد"),
    ]

    # --- مقاطع تحصیلی + تاریخ اثر + هواشناسی + نقشه ---
    from app.extractor import detect_effect, detect_levels
    from app.weather import assess_risk
    _mjp = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "map.js")
    _mj = open(_mjp, encoding="utf-8").read() if os.path.exists(_mjp) else ""
    extra += [
        ("elem" in detect_levels("مدارس ابتدایی تهران تعطیل شد")
         and "high" in detect_levels("دبیرستان‌های اصفهان تعطیل است"), "detect_levels: مقاطع"),
        ("شنبه" in detect_effect("شنبه و یکشنبه مدارس تعطیل است")
         and "فردا" in detect_effect("فردا مدارس تعطیل است")
         and "۱۵ آذر" in detect_effect("۱۵ آذر مدارس تعطیل است"), "detect_effect: تاریخ اثر"),
        (assess_risk(8, 2, -5, 40, 20)[0] == "high"
         and assess_risk(0, 2, 5, 20, 160)[0] == "high"
         and assess_risk(0, 0, 10, 20, 20)[0] == "low", "assess_risk: ریسک هواشناسی"),
        ("window.IRAN_PATHS" in _mj and _mj.count(": 'M") == 31, "map.js: ۳۱ استان"),
    ]

    # --- یادآوری + OCR ---
    from app.ocr import extract_text_from_image
    from app.reminders import is_due, parse_reminder
    _r1 = parse_reminder("07:30 کیف مدرسه")
    _r2 = parse_reminder("ساعت ۲۱ جلسه")
    extra += [
        (_r1 is not None and _r1["text"] == "کیف مدرسه"
         and _r2 is not None and _r2["text"] == "جلسه"
         and parse_reminder("") is None, "parse_reminder: یادآوری"),
        (is_due({"at": "2020-01-01T00:00:00+03:30"})
         and not is_due({"at": "2999-01-01T00:00:00+03:30"}), "is_due: سررسید"),
        (isinstance(extract_text_from_image(b"not-an-image"), str),
         "ocr: fallback امن"),
    ]
    for got, name in extra:
        status = "✅" if got else "❌"
        if got:
            ok += 1
        print(f"{status} {name}")

    total = len(SAMPLES) + len(extra)
    print(f"\n{ok}/{total} تست موفق")
    return 0 if ok == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
