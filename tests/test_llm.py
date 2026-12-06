"""The optional OpenRouter layer must fail closed when unconfigured."""
import asyncio
import os
import unittest
from unittest.mock import patch

from app.llm import review_trade


class OpenRouterSafetyTests(unittest.TestCase):
    def test_disabled_without_credentials_and_model(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(asyncio.run(review_trade({"action": "NO_TRADE"}, user_id=1)), "")

    def test_disabled_without_key_even_when_model_is_configured(self):
        with patch.dict(os.environ, {"OPENROUTER_MODEL": "google/gemini-3.8-flash"}, clear=True):
            self.assertEqual(asyncio.run(review_trade({"action": "NO_TRADE"}, user_id=2)), "")


if __name__ == "__main__":
    unittest.main()
