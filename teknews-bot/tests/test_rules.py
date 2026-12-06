# -*- coding: utf-8 -*-
"""تست قاعدهٔ ترکیبی هم‌داستانی + بودجه + مسیر «تکرار اجرای قبلی»."""
import asyncio
import math
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from teknews.pure import is_near_dup
from teknews import budget


def _v(c: float):
    """بردار ۲بعدی با cos= c نسبت به [1,0]."""
    return [c, math.sqrt(max(0.0, 1 - c * c))]


class TestHybridDedup(unittest.TestCase):
    def test_no_titles_pure_cos(self):
        self.assertTrue(is_near_dup(_v(0.9), [1, 0], 0.86))
        self.assertFalse(is_near_dup(_v(0.5), [1, 0], 0.86))

    def test_plain_threshold(self):
        a, b = "کارت گرافیک جدید معرفی شد", "دوربین جدید آمد"
        self.assertTrue(is_near_dup(_v(0.58), [1, 0], 0.56, a, b))
        self.assertFalse(is_near_dup(_v(0.55), [1, 0], 0.56, a, b))

    def test_shared_code_needs_hard_threshold(self):
        a, b = "Samsung Galaxy S26 camera", "Galaxy S26 battery"
        self.assertFalse(is_near_dup(_v(0.58), [1, 0], 0.56, a, b))   # زیر 0.62
        self.assertFalse(is_near_dup(_v(0.592), [1, 0], 0.56, a, b))  # دادهٔ واقعی
        self.assertTrue(is_near_dup(_v(0.71), [1, 0], 0.56, a, b))    # GPT-6 واقعی

    def test_score_guard(self):
        win, final = "رئال ۲-۱ بارسلونا", "رئال صعود به فینال"
        self.assertFalse(is_near_dup(_v(0.72), [1, 0], 0.56, win, final))  # دادهٔ واقعی
        self.assertFalse(is_near_dup(_v(0.80), [1, 0], 0.56, win, final))
        self.assertTrue(is_near_dup(_v(0.86), [1, 0], 0.56, win, final))
        self.assertFalse(is_near_dup(_v(0.89), [1, 0], 0.56,
                                     "رئال ۲-۱ بارسلونا", "رئال ۳-۰ اتلتیکو"))
        self.assertTrue(is_near_dup(_v(0.91), [1, 0], 0.56,
                                    "رئال ۲-۱ بارسلونا", "رئال ۳-۰ اتلتیکو"))


class TestBudget(unittest.TestCase):
    def setUp(self):
        self._old = budget._DIR
        from pathlib import Path
        budget._DIR = Path(tempfile.mkdtemp())

    def tearDown(self):
        budget._DIR = self._old

    def test_spend_limit(self):
        self.assertTrue(budget.spend("x", 2, "day"))
        self.assertTrue(budget.spend("x", 2, "day"))
        self.assertFalse(budget.spend("x", 2, "day"))   # سقف تمام

    def test_n_amount(self):
        self.assertTrue(budget.spend("y", 100, "month", n=60))
        self.assertTrue(budget.spend("y", 100, "month", n=40))
        self.assertFalse(budget.spend("y", 100, "month", n=1))


class TestCrossRunSkip(unittest.TestCase):
    def test_known_story_from_previous_run_is_dropped(self):
        from teknews.dedup import Deduplicator
        from teknews.infra import MemoryQueue

        title = "خبر تکراری از اجرای قبلی"

        class L:
            async def embed(self, text):
                from teknews.pure import hash_embed
                return hash_embed(text, 384)

        async def vs(vec):
            return ("oldhost", title, vec)      # همسایهٔ DB با همان بردار

        seen = os.path.join(tempfile.mkdtemp(), "seen.txt")

        async def run():
            d = Deduplicator(MemoryQueue(None, "i"), MemoryQueue(None, "o"),
                             llm=L(), similarity=0.56, seen_file=seen)
            d.vector_search = vs
            ok = await d.handle({"title": title, "text": title,
                                 "url": "https://t.test/2", "source_name": "T",
                                 "source_type": "news", "uid": "bb22"})
            return ok, len(d._clusters)

        ok, n = asyncio.run(run())
        self.assertFalse(ok)          # حذف بی‌صدا
        self.assertEqual(n, 0)        # خوشه‌ای ساخته نشد


class TestUpstashCache(unittest.TestCase):
    def setUp(self):
        self._old = budget._DIR
        from pathlib import Path
        budget._DIR = Path(tempfile.mkdtemp())

    def tearDown(self):
        budget._DIR = self._old

    def test_budget_cap_blocks_excess_and_claim_once_failsafe(self):
        from teknews.infra import UpstashCache
        up = UpstashCache("https://invalid.upstash.local", "tok", daily_limit=1)
        # اولین فراخوانی روی شبکه خطا می‌دهد ولی failsafe باید True برگرداند (خبر نسوزد)
        self.assertTrue(asyncio.run(up.claim_once("seen:test1")))
        # دومین فراخوانی به سقف بودجهٔ ۱ می‌خورد و بدون درخواست شبکه، failsafe=True برمی‌گرداند
        self.assertTrue(asyncio.run(up.claim_once("seen:test2")))
        self.assertIsNone(asyncio.run(up.get("k")))


class TestSentryHandler(unittest.TestCase):
    def setUp(self):
        self._old = budget._DIR
        from pathlib import Path
        budget._DIR = Path(tempfile.mkdtemp())

    def tearDown(self):
        budget._DIR = self._old

    def test_dsn_parse_and_dedup_and_budget(self):
        from teknews.infra import SentryHandler, parse_sentry_dsn
        dsn = "https://abc123key@o99.ingest.de.sentry.io/445566"
        parsed = parse_sentry_dsn(dsn)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed[0], "https://o99.ingest.de.sentry.io/api/445566/store/")
        sh = SentryHandler(daily_limit=2, dedup_sec=300)
        self.assertTrue(sh.should_send("err A", dsn))
        # همان خطا در بازهٔ ۵دقیقه‌ای دوباره فرستاده نمی‌شود
        self.assertFalse(sh.should_send("err A", dsn))
        self.assertTrue(sh.should_send("err B", dsn))
        # خطای سوم به سقف بودجهٔ روزانه (۲) می‌خورد
        self.assertFalse(sh.should_send("err C", dsn))


class TestQualityFixes(unittest.TestCase):
    def test_off_topic_filter(self):
        from teknews.verify import is_tech_relevant
        self.assertFalse(is_tech_relevant("تهران فردا بارانی؛ احتمال بارش بالا است", "", "Zoomit"))
        self.assertFalse(is_tech_relevant("5 caravan and motorhome sites in Hall Farm", "", "GOV.UK"))
        self.assertFalse(is_tech_relevant("خط‌کشی ۵ هزار کیلومتری جاده‌های خوزستان", "", "Digiato"))
        self.assertFalse(is_tech_relevant("Seized Russian Oligarch Yachts Cost Millions in Port", "", "NewsData-Tech"))
        self.assertTrue(is_tech_relevant("اپل تراشه جدید M5 را معرفی کرد", "", "Zoomit"))
        self.assertTrue(is_tech_relevant("UK government announces new AI safety institute rules", "", "GOV.UK"))

    def test_sanitize_body_and_mixed_word(self):
        from teknews.localize import _has_mixed_word, sanitize_body
        cleaned = sanitize_body("بازنویسی خبر: این **قابلیت جدید** عالیه")
        self.assertEqual(cleaned, "این قابلیت جدید عالیه")
        self.assertTrue(_has_mixed_word("کazinوهای قفل‌شده"))
        self.assertFalse(_has_mixed_word("کازینوهای قفل‌شده در GTA 6"))

    def test_untranslated_en_and_facts(self):
        from teknews.pure import extract_facts
        from teknews.writer import validate_title
        facts = extract_facts("Common problems with Fitbit devices and how to fix them")
        self.assertNotIn("Common", facts)
        self.assertIn("Fitbit", facts)
        ok, reason = validate_title("🤖 چرا رفع خطای Common تو فیت‌بیت برای سلامتت مهمه؟")
        self.assertFalse(ok)
        self.assertEqual(reason, "latin-word")


if __name__ == "__main__":
    unittest.main()
