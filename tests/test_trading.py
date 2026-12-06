"""Unit tests for the user-provided trading-plan evaluator."""
import html
import json
import unittest
from datetime import datetime, timedelta, timezone

from app.trading import TradeDataError, analyze, validate_payload


def make_payload():
    candles = {}
    now = datetime(2026, 12, 6, tzinfo=timezone.utc)
    for tf in ("1d", "4h", "1h"):
        rows = []
        for i in range(20):
            base = 80 + i if i < 15 else 100 + (i - 15) * 0.1
            rows.append({
                "time": (now - timedelta(hours=(19 - i))).isoformat(),
                "open": base, "high": base + 0.5, "low": base - 0.5,
                "close": base + 0.2, "volume": 10 if i < 19 else 12,
            })
        candles[tf] = rows
    return {
        "symbol": "TEST", "timeframe": "4h", "entry_timeframe": "1h", "style": "intraday",
        "balance": 1000, "risk_pct": 0.5, "point_value_per_unit": 1,
        "candles": candles,
        "indicators": {"atr": 2, "ema_fast": 100, "ema_slow": 99, "rsi": 55,
                       "macd": 2, "macd_signal": 1, "relative_volume": 1.2},
        "derivatives": {"bias": "bullish", "funding": 0, "open_interest": 10, "liquidations": 0},
        "macro": {"bias": "bullish", "dxy": "down", "rates": "stable", "equities": "up", "btc_dominance": "flat"},
        "timing": {"session": "london", "weekend": False, "high_impact_news_within_hours": False},
        "setup": {"direction": "BUY", "entry": 100.5, "stop_loss": 98.5,
                  "take_profits": [104, 105], "win_probability": 55, "trigger": "close above confirmed level"},
    }


class TradingEvaluatorTests(unittest.TestCase):
    def test_approves_only_when_all_gates_pass(self):
        report, metrics = analyze(make_payload())
        self.assertEqual(metrics["action"], "BUY")
        self.assertGreaterEqual(metrics["score"], 70)
        self.assertGreater(metrics["ev"], 0)
        self.assertIn('"action": "BUY"', html.unescape(report))

    def test_high_impact_news_forces_no_trade(self):
        payload = make_payload()
        payload["timing"]["high_impact_news_within_hours"] = True
        _, metrics = analyze(payload)
        self.assertEqual(metrics["action"], "NO_TRADE")
        self.assertTrue(any("خبر" in reason for reason in metrics["hard_reasons"]))

    def test_missing_contract_multiplier_forces_no_trade(self):
        payload = make_payload()
        del payload["point_value_per_unit"]
        _, metrics = analyze(payload)
        self.assertEqual(metrics["action"], "NO_TRADE")

    def test_inconsistent_ohlc_is_rejected(self):
        payload = make_payload()
        payload["candles"]["1h"][0]["low"] = 1000
        with self.assertRaises(TradeDataError):
            validate_payload(payload)

    def test_out_of_order_candles_are_rejected(self):
        payload = make_payload()
        payload["candles"]["1h"][3], payload["candles"]["1h"][4] = payload["candles"]["1h"][4], payload["candles"]["1h"][3]
        with self.assertRaises(TradeDataError):
            validate_payload(json.dumps(payload))


if __name__ == "__main__":
    unittest.main()
