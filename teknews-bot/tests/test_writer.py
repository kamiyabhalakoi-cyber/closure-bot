# -*- coding: utf-8 -*-
"""تست ۱) قوانین تیتر — رد شدن عنوان انگلیسی/ناقص/قالبی، و منتشر نشدن خبر بی‌تیتر معتبر."""
import asyncio
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from teknews.writer import (classify_item, decide_publication, pick_valid_title,
                            validate_title)

try:
    import teknews.titles as titles_mod
    HAS_TITLES = True
except Exception:                       # yaml در محیط تست نباشد
    HAS_TITLES = False


class TestTitleValidation(unittest.TestCase):
    def test_reject_english_title(self):
        ok, reason = validate_title("What is the 80-20 rule for phone battery life")
        self.assertFalse(ok)
        self.assertIn(reason, ("not-persian", "latin-ratio"))

    def test_reject_truncated_title(self):
        ok, reason = validate_title("شارژ باتری گوشی تا ۱۰۰ درصد؛ این یعنی")
        self.assertFalse(ok)          # جملهٔ ناتمام با «؛»
        ok2, _ = validate_title("گوگل قابلیت تازه‌ای معرفی کرد، اما هنوز …")
        self.assertFalse(ok2)

    def test_reject_template_phrase(self):
        ok, reason = validate_title("یک خبر مهم دیگر از دنیای تکنولوژی: باتری گوشی")
        self.assertFalse(ok)
        self.assertTrue(reason.startswith("banned"))

    def test_reject_raw_source_copy(self):
        src = "قانون ۲۰-۸۰ باتری گوشی و چرایی اهمیت آن برای عمر باتری"
        ok, reason = validate_title(src, source_title=src)
        self.assertFalse(ok)
        self.assertEqual(reason, "raw-copy")

    def test_accept_good_persian_title(self):
        ok, _ = validate_title(
            "🔋 قانون ۲۰-۸۰؛ رازی که باتری گوشی‌ات رو سال‌ها سالم نگه می‌داره")
        self.assertTrue(ok)

    def test_fact_lock_blocks_invented_numbers(self):
        self.assertIsNone(pick_valid_title(
            ["🔋 قانون ۹۰-۱۰؛ عادتی که عمر باتری رو زیاد می‌کنه"],
            "قانون ۲۰-۸۰ باتری", "شارژ بین ۲۰ تا ۸۰ درصد نگه داشته شود"))


class TestPublicationPolicy(unittest.TestCase):
    def test_single_source_low_cred_never_publishes(self):
        publish, breaking = decide_publication(9.0, 1, 120, 5, "news")
        self.assertFalse(publish)      # نه با برچسب، نه بی‌برچسب

    def test_guide_does_not_need_multi_source(self):
        publish, _ = decide_publication(5.8, 1, 300, 4, "guide")
        self.assertTrue(publish)

    def test_classify_guide(self):
        self.assertEqual(
            classify_item("What is the 80-20 rule for phone battery?"), "guide")


class TestMakeTitleDrop(unittest.TestCase):
    @unittest.skipUnless(HAS_TITLES, "titles module needs PyYAML")
    def test_no_valid_title_means_no_publish(self):
        """اگر بعد از ۳ بازتولید عنوان معتبر نشد، خبر منتشر نمی‌شود (None)."""
        cluster = {"lead": {"title": "What is the 80-20 rule for phone battery",
                            "text": "Keeping your phone between 20 and 80 percent."}}

        async def bad_translate(text, llm=None):
            return text                # «ترجمه» خراب → انگلیسی می‌ماند

        orig = titles_mod.translate_fa
        titles_mod.translate_fa = bad_translate
        try:
            res = asyncio.run(titles_mod.make_title(cluster))
        finally:
            titles_mod.translate_fa = orig
        self.assertIsNone(res)

    @unittest.skipUnless(HAS_TITLES, "titles module needs PyYAML")
    def test_persian_title_generated_and_valid(self):
        cluster = {"lead": {"title": "New battery rule for phones",
                            "text": "The 80-20 rule keeps battery healthy."}}

        async def good_translate(text, llm=None):
            return "قانون ۸۰-۲۰ باتری گوشی چیست و چرا برای سلامت باتری مهم است"

        orig = titles_mod.translate_fa
        titles_mod.translate_fa = good_translate
        try:
            res = asyncio.run(titles_mod.make_title(cluster))
        finally:
            titles_mod.translate_fa = orig
        self.assertIsNotNone(res)
        ok, reason = validate_title(res)
        self.assertTrue(ok, reason)


if __name__ == "__main__":
    unittest.main()
