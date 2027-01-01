import json, os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from ayin import sectors
from ayin.scanner import ticker_sector, SECTOR_ETFS
import main

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UNIVERSE = [l.strip() for l in open(os.path.join(ROOT, "data/universe.txt")) if l.strip()]

class SectorsTest(unittest.TestCase):
    def test_normalize_aliases(self):
        cases = {"Information Technology": "Technology",
                 "Communication Services": "Communication",
                 "Consumer Cyclical": "ConsumerDisc",
                 "Consumer Defensive": "ConsumerStaples",
                 "Health Care": "Health", "Basic Materials": "Materials",
                 "Financial Services": "Financials", "Real Estate": "RealEstate"}
        for raw, want in cases.items():
            self.assertEqual(sectors.normalize_sector(raw), want, raw)
        self.assertIsNone(sectors.normalize_sector(""))
        self.assertIsNone(sectors.normalize_sector("not a sector"))

    def test_file_coverage_and_taxonomy(self):
        cov = sectors.coverage(UNIVERSE)
        self.assertGreaterEqual(cov["pct"], 95.0, cov)
        records = sectors.load_sector_records()
        for ticker, rec in records.items():
            self.assertIn(ticker, UNIVERSE)
            self.assertIn(rec["sector"], sectors.CANONICAL)
            self.assertTrue(rec["source"], ticker)  # provenance, not invented
        doc = json.load(open(os.path.join(ROOT, "data/sectors.json")))
        self.assertEqual(doc["_meta"]["covered"], cov["covered"])
        self.assertEqual(sorted(doc["_meta"]["missing"]), sorted(cov["missing"]))
        self.assertTrue(os.path.exists(os.path.join(ROOT, "data/sectors_coverage.md")))

    def test_known_tickers(self):
        m = sectors.load_sectors()
        self.assertEqual(m["AAPL"], "Technology")
        self.assertEqual(m["JPM"], "Financials")
        self.assertEqual(m["XOM"], "Energy")
        self.assertEqual(m["AMZN"], "ConsumerDisc")

    def test_scanner_and_backtest_wiring(self):
        # scanner: file wins over Yahoo fundamentals; fallback normalised
        self.assertEqual(ticker_sector("AAPL", {"sector": "Energy"}), "Technology")
        self.assertEqual(ticker_sector("ZZZZ", {"sector": "Consumer Cyclical"}),
                         "ConsumerDisc")
        self.assertIsNone(ticker_sector("SPY", {}))  # ETF: NA, not invented
        # every canonical sector has a scanner ETF and vice versa
        self.assertEqual(set(SECTOR_ETFS.values()), set(sectors.CANONICAL))
        # backtest entry point (main.load_sectors) reads the same file
        self.assertEqual(main.load_sectors(["AAPL", "JPM"]),
                         {"AAPL": "Technology", "JPM": "Financials"})

if __name__ == "__main__":
    unittest.main()
