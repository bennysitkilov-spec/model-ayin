"""Unit tests for ayin.api_sources: NA handling, rate budget, no key leakage."""
import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ayin import api_sources, report  # noqa: E402

ENV = [v[0] for v in api_sources.SOURCES.values()]


class FakeResp:
    def __init__(self, status=200, payload=None):
        self.status_code = status
        self._payload = payload
        self.headers = {}

    def json(self):
        return self._payload


class ApiSourcesTest(unittest.TestCase):
    def setUp(self):
        api_sources.reset_state()
        self._saved = {k: os.environ.pop(k, None) for k in ENV}
        for source in api_sources.SOURCES:
            os.environ[f"AYIN_RATE_{source.upper()}_MIN_INTERVAL_S"] = "0"

    def tearDown(self):
        for k in ENV:
            os.environ.pop(k, None)
            if self._saved.get(k) is not None:
                os.environ[k] = self._saved[k]
        api_sources.reset_state()

    def test_eight_sources(self):
        self.assertEqual(list(api_sources.SOURCES),
                         ["alphavantage", "finnhub", "fmp", "fred", "massive",
                          "tiingo", "tradytics", "twelvedata"])

    def test_no_key_is_na_with_source_and_available_ts(self):
        for rec in api_sources.fetch_all("AAPL"):
            self.assertEqual(rec["status"], "NA_NO_KEY")
            self.assertTrue(rec["source"])
            self.assertTrue(rec["available_ts"])
            self.assertIsNone(rec["data"])

    def test_ok_and_empty_and_http_na(self):
        os.environ["FINNHUB_API_KEY"] = "test-key-not-real"
        with mock.patch.object(api_sources.requests, "get",
                               return_value=FakeResp(200, {"c": 10, "t": 1700000000})):
            rec = api_sources.finnhub("AAPL")
        self.assertEqual(rec["status"], "OK")
        self.assertEqual(rec["data"]["c"], 10)
        api_sources.reset_state()
        with mock.patch.object(api_sources.requests, "get",
                               return_value=FakeResp(200, {"c": 0})):
            self.assertEqual(api_sources.finnhub("ZZZZ")["status"], "NA_EMPTY")
        api_sources.reset_state()
        with mock.patch.object(api_sources.requests, "get",
                               return_value=FakeResp(403, {})):
            self.assertEqual(api_sources.finnhub("MSFT")["status"], "NA_HTTP_403")

    def test_error_never_leaks_key(self):
        os.environ["FMP_API_KEY"] = "SECRETVALUE123"
        boom = Exception("failed https://x?apikey=SECRETVALUE123")
        with mock.patch.object(api_sources.requests, "get", side_effect=boom):
            rec = api_sources.fmp("AAPL")
        self.assertEqual(rec["status"], "NA_ERROR")
        self.assertNotIn("SECRETVALUE123", json.dumps(rec))

    def test_rate_budget(self):
        os.environ["TIINGO_API_KEY"] = "k"
        os.environ["AYIN_RATE_TIINGO_BUDGET"] = "1"
        api_sources.reset_state()
        payload = [{"last": 5, "timestamp": "2027-01-01"}]
        with mock.patch.object(api_sources.requests, "get",
                               return_value=FakeResp(200, payload)):
            self.assertEqual(api_sources.tiingo("AAPL")["status"], "OK")
            self.assertEqual(api_sources.tiingo("MSFT")["status"], "NA_RATE_BUDGET")

    def test_enrich_and_report_uses_all_eight(self):
        results = [{"ticker": "AAPL", "verdict": "CANDIDATE", "price": 1,
                    "scores": {}, "plan": {}, "as_of": "2027-01-01",
                    "source": "yahoo"}]
        summary = api_sources.enrich_candidates(results, top_n=1)
        self.assertEqual([r["source"] for r in results[0]["api_sources"]],
                         list(api_sources.SOURCES))
        text = report.build({"results": results, "errors": [],
                             "api_sources": summary, "macro_fred": None},
                            {}, {}, {})
        for source in api_sources.SOURCES:
            self.assertIn(source, text)
        self.assertIn("available_ts", text)
        self.assertIn("NA_NO_KEY", text)


if __name__ == "__main__":
    unittest.main()
