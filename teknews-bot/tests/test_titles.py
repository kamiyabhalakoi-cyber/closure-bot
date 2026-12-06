"""تست موتور ۴ — قفل واقعیت، امتیاز تایتل، انتخاب بهترین."""
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from teknews.pure import StyleGuide, extract_facts, fact_lock, score_title, pick_title


class TestTitles(unittest.TestCase):
    def setUp(self):
        self.style = StyleGuide()
        self.src = ("TSMC began construction of its fifth Arizona chip plant. "
                    "The company plans a $100 billion investment in US manufacturing.")

    def test_fact_lock_passes_when_numbers_in_source(self):
        self.assertTrue(fact_lock("TSMC یک کارخانهٔ پنجم با ۱۰۰ میلیارد دلار ساخت", self.src))

    def test_fact_lock_blocks_invented_numbers(self):
        self.assertFalse(fact_lock("TSMC یک کارخانه با ۹۹۹ میلیارد دلار ساخت", self.src))

    def test_fact_lock_blocks_invented_names(self):
        self.assertFalse(fact_lock("Samsung و TSMC کارخانه ساختند", self.src))

    def test_score_rejects_too_long_and_forbidden(self):
        self.assertLess(score_title("x" * 120, self.style, True), 0)
        self.assertLess(score_title("این خبر شوکه شدیم حتما ببینید", self.style, True),
                        score_title("TSMC ساخت پنجمین کارخانه در آریزونا را آغاز کرد", self.style, True))

    def test_pick_title_chooses_best_of_five(self):
        cands = [
            "TSMC ساخت پنجمین کارخانهٔ تراشه در آریزونا را آغاز کرد 🚀",
            "TSMC ۱۰۰ میلیارد دلار در تولید آمریکا سرمایه‌گذاری می‌کند",
            "TSMC 999 کارخانه ساخت",          # قفل واقعیت رد می‌کند
        ]
        best = pick_title(cands, self.style, self.src)
        self.assertIn("TSMC", best)
        self.assertNotIn("999", best)

    def test_pick_title_none_if_all_fail_lock(self):
        self.assertIsNone(pick_title(["TSMC 77777 خطا"], self.style, self.src))

    def test_extract_facts_finds_numbers(self):
        facts = extract_facts("Investment of $100 billion and 5 plants")
        self.assertTrue(any("100" in f for f in facts))


if __name__ == "__main__":
    unittest.main()
