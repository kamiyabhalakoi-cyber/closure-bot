"""تست موتور ۲ — نرمال‌سازی URL و حذف تکراریِ معنایی."""
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from teknews.pure import (normalize_url, hash_embed, cosine, is_near_dup)


class TestDedup(unittest.TestCase):
    def test_normalize_strips_tracking(self):
        a = normalize_url("https://www.Example.com/x/?utm_source=tg&fbclid=abc&b=2")
        b = normalize_url("https://example.com/x?b=2")
        self.assertEqual(a, b)

    def test_normalize_trailing_slash_and_fragment(self):
        self.assertEqual(normalize_url("https://a.com/p/#top"),
                         normalize_url("https://a.com/p"))

    def test_same_story_similar_vectors(self):
        v1 = hash_embed("OpenAI launches a new reasoning model for developers")
        v2 = hash_embed("OpenAI launches new reasoning model for developers")
        self.assertTrue(is_near_dup(v1, v2, threshold=0.5))

    def test_different_story_not_dup(self):
        v1 = hash_embed("Apple releases new MacBook with M5 chip")
        v2 = hash_embed("NASA rover finds water evidence on Mars surface")
        self.assertFalse(is_near_dup(v1, v2, threshold=0.86))

    def test_cosine_bounds(self):
        v = hash_embed("anything at all")
        self.assertAlmostEqual(cosine(v, v), 1.0, places=5)


if __name__ == "__main__":
    unittest.main()
