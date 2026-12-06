# 🚀 teknews-bot — سیستم اتوماسیون کامل خبری تکنولوژی

ربات ادمین گروه/کانال تکنولوژی: جمع‌آوری از منابع معتبر جهانی (سایت‌های خبری،
منابع دولتی و رسمی، شبکه‌های اجتماعی) ← پالایش و حذف تکراری ← ارزیابی و
راستی‌آزمایی ← تایتل اختصاصیِ انسانی ← ترجمه و بومی‌سازیِ فارسی ← انتشار
۲۴ ساعته با رفتار انسانی. همه‌چیز بدون دخالت ادمین.

## معماری — هفت موتور مستقل با صف Redis

```
منابع (YAML) ─▶ ① Collector ─▶ q:raw
                ② Dedup (URL norm + pgvector + خوشه) ─▶ q:clusters
                ③ Verify (امتیاز اهمیت + تک‌منبعی + breaking) ─▶ q:scored
                ④ Titles (۵ کاندید + قفل واقعیت + امتیاز) ─▶ q:titled
                ⑤ Localize (فارسی روان + ۲–۴ خط + اصطلاحات فنی) ─▶ q:localized
                ⑥ Publish (aiogram 3 + rate limit + 429 + دکمهٔ منبع + پین)
                ⑦ Human (ریتم تصادفی + سکوت شبانه + قالب متنوع + مدیریت گروه)
```

## درخت پروژه

```
teknews-bot/
├── docker-compose.yml · Dockerfile · .env.example · requirements.txt
├── config/
│   ├── sources.yaml        # منابع: نوع، زبان، اعتبار ۱–۱۰، بازهٔ پایش
│   ├── style_guide.yaml    # راهنمای سبک تایتل (قابل ویرایش)
│   └── settings.yaml       # آستانه‌ها، ساعات سکوت، مoderation
├── teknews/
│   ├── pure.py             # الگوریتم‌های خالص (تست‌پذیر بدون وابستگی)
│   ├── infra.py            # Redis · PostgreSQL+pgvector · LLM · لاگ ساختاریافته
│   ├── collector.py        # ① · dedup.py ② · verify.py ③ · titles.py ④
│   ├── localize.py         # ⑤ · publish.py ⑥ · human.py ⑦
│   ├── pipeline.py         # سیم‌کشی موتورها
│   └── bot_app.py          # /pause /resume /status /stats · REVIEW · گروه
└── tests/                  # تست‌های اصلی (بدون نیاز به زیرساخت)
```

## راه‌اندازی

```bash
cp .env.example .env        # کلیدها را پر کنید
docker compose up -d --build
docker compose logs -f pipeline
```

- **AUTO**: انتشار کاملاً خودکار. **REVIEW**: هر خبر قبل از انتشار با دکمهٔ ✅/❌
  برای ادمین در چت خصوصی می‌رود (`MODE=REVIEW` در `.env`).
- دستورات ادمین: `/pause` `/resume` `/status` `/stats`
- health check: `GET :8080/healthz`
- گزارش آماری روزانه: ساعت ۲۱ به چت ادمین.

## تست‌ها

```bash
python -m unittest discover -s tests -v
```

## مفروضات

1. **نام گروه/کانال** از `.env` با `TARGET_CHAT` خوانده می‌شود (جای `[نام گروه]`).
2. **LLM** از نوع OpenAI-compatible است (`LLM_API_BASE`/`LLM_API_KEY`). بدون کلید،
   fallback کامل فعال است: تایتل‌های قالبیِ قفل‌واقعیت‌دار + ترجمهٔ گوگل + embedding هش لغوی.
3. طبق این پرامپت، **«همیشه نام منبع و لینک»** در پست‌ها درج می‌شود (دکمهٔ «مشاهدهٔ منبع»).
4. ابعاد embedding برای pgvector روی ۲۵۶ یکدست شده (fallback hash)؛ با مدل واقعی
   نیز به ۲۵۶ فشرده/نگاشت می‌شود تا اسکیما ساده بماند.
5. احترام به robots.txt و شرایط استفاده؛ بدون اسکرپ تهاجمی (poll فاصله‌دار).
6. خبر تک‌منبعی: فقط با امتیاز ≥ ۷ و برچسب «⚠️ تأییدنشده»؛ در غیر این صورت منتشر نمی‌شود.
