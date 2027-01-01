"""Offline unit tests for ayin.finnhub_ws (no key, no network)."""
import json
import unittest

from ayin import finnhub_ws as fw


class TestFinnhubWs(unittest.TestCase):
    def test_portfolio_is_24_unique(self):
        self.assertEqual(len(fw.PORTFOLIO_TICKERS), 24)
        self.assertEqual(len(set(fw.PORTFOLIO_TICKERS)), 24)
        self.assertEqual(fw.load_portfolio(), list(fw.PORTFOLIO_TICKERS))

    def test_parse_trade(self):
        raw = json.dumps({"type": "trade", "data": [
            {"s": "NVDA", "p": 131.5, "t": 1700000000000, "v": 10},
            {"s": "O", "p": 55.1, "t": 1700000000001, "v": 3}]})
        kind, trades = fw.parse_message(raw)
        self.assertEqual(kind, "trade")
        self.assertEqual(trades[0], {"ticker": "NVDA", "price": 131.5,
                                     "volume": 10, "ts_ms": 1700000000000})
        self.assertEqual(len(trades), 2)

    def test_parse_ping_and_garbage(self):
        self.assertEqual(fw.parse_message('{"type":"ping"}'), ("ping", []))
        self.assertEqual(fw.parse_message("not json"), ("other", []))

    def test_sanitize_never_leaks_key(self):
        out = fw.sanitize("fail wss://ws.finnhub.io?token=SECRET123 x",
                          key="SECRET123")
        self.assertNotIn("SECRET123", out)
        self.assertIn("token=***", out)

    def test_missing_key_fails_cleanly(self):
        result = fw.FinnhubRealtime(api_key="").run(seconds=1)
        self.assertFalse(result["connected"])
        self.assertIn("FINNHUB_API_KEY", result["error"])


if __name__ == "__main__":
    unittest.main()
