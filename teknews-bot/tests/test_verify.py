"""تست موتور ۳ — امتیاز اهمیت، قانون تک‌منبعی، خبر فوری."""
import sys, time, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from teknews.pure import importance_score, decide_publication


class TestVerify(unittest.TestCase):
    def test_multi_source_high_cred_scores_high(self):
        s = importance_score(9, 4, age_minutes=30, topic_fit=0.8, engagement=0.6)
        self.assertGreater(s, 7.5)

    def test_old_low_cred_scores_low(self):
        s = importance_score(3, 1, age_minutes=60 * 24, topic_fit=0.3, engagement=0.1)
        self.assertLess(s, 5)

    def test_single_source_gets_unverified_label(self):
        publish, breaking, unverified = decide_publication(7.5, 1, 20)
        self.assertTrue(publish and unverified)

    def test_single_source_low_score_dropped(self):
        publish, _, _ = decide_publication(5.0, 1, 20)
        self.assertFalse(publish)

    def test_breaking_requires_fresh_and_high(self):
        _, breaking, _ = decide_publication(8.0, 3, 10)
        self.assertTrue(breaking)
        _, breaking2, _ = decide_publication(8.0, 3, 300)
        self.assertFalse(breaking2)

    def test_normal_news_threshold(self):
        publish, breaking, unverified = decide_publication(6.2, 3, 120)
        self.assertTrue(publish)
        self.assertFalse(breaking)
        self.assertFalse(unverified)


if __name__ == "__main__":
    unittest.main()
