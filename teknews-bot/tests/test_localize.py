"""تست موتور ۵ — خلاصه‌سازی ۲ تا ۴ خطی + تشخیص فارسی + اصطلاحات فنی."""
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from teknews.pure import trim_summary
from teknews.localize import keep_tech_terms


class TestLocalize(unittest.TestCase):
    def test_trim_summary_limits_sentences(self):
        text = "A one. B two. C three. D four. E five. F six."
        out = trim_summary(text, max_sentences=4)
        self.assertLessEqual(out.count("."), 4)
        self.assertNotIn("F six", out)

    def test_trim_summary_caps_chars(self):
        text = "word " * 300 + "."
        out = trim_summary(text, max_chars=200)
        self.assertLessEqual(len(out), 201)

    def test_keep_tech_terms_adds_persian(self):
        out = keep_tech_terms("The future of machine learning is bright.")
        self.assertIn("یادگیری ماشین", out)
        self.assertIn("machine learning", out.lower())

    def test_keep_tech_terms_noop_when_absent(self):
        out = keep_tech_terms("هوا ابری است.")
        self.assertEqual(out, "هوا ابری است.")


if __name__ == "__main__":
    unittest.main()
