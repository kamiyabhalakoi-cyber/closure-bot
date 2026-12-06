"""تست موتور ۷ — ریتم انسانی، ساعات سکوت، اسپم، پلکان مجازات، صداقت."""
import datetime, random, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from teknews.pure import (TemplateMixer, honest_bot_answer, in_quiet_hours,
                          moderation_action, next_gap_minutes, spam_score)


class TestHuman(unittest.TestCase):
    def test_gap_within_bounds_and_varies(self):
        rng = random.Random(7)
        gaps = [next_gap_minutes(rng) for _ in range(50)]
        self.assertTrue(all(18 <= g <= 95 for g in gaps))
        self.assertGreater(len(set(round(g) for g in gaps)), 5)   # تصادفی واقعی

    def test_quiet_hours(self):
        self.assertTrue(in_quiet_hours(2 * 60))      # ۰۲:۰۰ سکوت
        self.assertFalse(in_quiet_hours(12 * 60))    # ظهر فعال

    def test_spam_many_links(self):
        self.assertGreaterEqual(spam_score("ببین https://a.com https://b.com https://c.com"), 1.5)

    def test_spam_banned_words(self):
        self.assertGreaterEqual(spam_score("سود تضمینی ارز دیجیتال رایگان 🎰"), 2.0)

    def test_normal_message_not_spam(self):
        self.assertLess(spam_score("سلام چه خبر؟ دربارهٔ این خبر بیشتر بگید"), 1.0)

    def test_moderation_escalates(self):
        self.assertEqual(moderation_action(0, 0), "warn")
        self.assertEqual(moderation_action(1, 0), "mute_6h")
        self.assertEqual(moderation_action(1, 1), "mute_24h")
        self.assertEqual(moderation_action(2, 2), "ban")

    def test_honest_bot_answer(self):
        self.assertIsNotNone(honest_bot_answer("راستی تو رباتی؟"))
        self.assertIsNone(honest_bot_answer("این خبر چی شد؟"))

    def test_template_mixer_no_recent_repeat(self):
        rng = random.Random(3)
        mixer = TemplateMixer()
        picks = [mixer.pick(mixer.openers, rng) for _ in range(10)]
        for i in range(len(picks) - 1):
            self.assertNotEqual(picks[i], picks[i + 1])


if __name__ == "__main__":
    unittest.main()
