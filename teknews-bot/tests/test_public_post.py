# -*- coding: utf-8 -*-
"""تست ۲) پست نهایی — بدون URL و بدون «منبع» در پست عمومی؛ منبع فقط در پیش‌نمایش REVIEW."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from teknews.publish import build_caption, build_preview
from teknews.writer import SIGNATURE

JOB = {
    "post_title": "🔋 قانون ۲۰-۸۰؛ رازی که باتری گوشی‌ات رو سال‌ها سالم نگه می‌داره",
    "summary": "شارژ رو بین ۲۰ تا ۸۰ درصد نگه دار تا باتری عمر بیشتری کنه. "
               "جزئیات بیشتر در https://example.com/battery و www.example.com.",
    "hashtags": ["#باتری", "#گوشی", "#فناوری"],
    "score": 7.1,
    "content_class": "guide",
    "lead": {"title": "What is the 80-20 rule for phone battery?",
             "url": "https://www.engadget.com/battery-80-20",
             "source_name": "Engadget"},
}


class TestPublicPostClean(unittest.TestCase):
    def test_public_caption_has_no_url_and_no_source(self):
        cap = build_caption(JOB)
        self.assertNotIn("http", cap.lower())
        self.assertNotIn("www.", cap.lower())
        self.assertNotIn("منبع", cap)          # خط «منبع» حذف شده
        self.assertNotIn("مشاهده", cap)         # دکمهٔ «مشاهدهٔ منبع» حذف شده
        self.assertNotIn("engadget", cap.lower())

    def test_public_caption_ends_with_signature_and_hashtags(self):
        cap = build_caption(JOB)
        self.assertTrue(cap.rstrip().endswith(SIGNATURE))
        self.assertGreaterEqual(cap.count("#"), 2)   # ۲ تا ۳ هشتگ فارسی

    def test_preview_shows_source_only_in_review(self):
        pv = build_preview(JOB)
        self.assertIn("منبع", pv)              # منبع فقط در پیش‌نمایش خصوصی
        self.assertIn("https://www.engadget.com/battery-80-20", pv)

    def test_caption_cleans_html_from_legacy_or_cached_summary(self):
        job = {**JOB, "summary": (
            '<p>خرید دوربین حرفه‌ای شدنیه.</p>'
            '<p>The post Camera deal appeared first on <a href="https://example.com">Example</a>.</p>'
        )}
        cap = build_caption(job)
        self.assertIn("خرید دوربین حرفه‌ای شدنیه.", cap)
        self.assertNotIn("&lt;p", cap.lower())
        self.assertNotIn("<p>", cap.lower())
        self.assertNotIn("href", cap.lower())
        self.assertNotIn("appeared first on", cap.lower())
        self.assertNotIn("example.com", cap.lower())


if __name__ == "__main__":
    unittest.main()
