"""Regression: backtest sector/stop/risk sizing.
Bug: 1%-risk sizing with a tight stop (risk/entry < 3.33%) implies notional
>30% sector cap, so every such trade was skipped (SECTOR_CAP) instead of
being capped; UNKNOWN sector was one shared bucket; capital was occupied
from signal_date instead of entry_date; trades lacked entry_date/stop/target.
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from ayin import backtest

def T(ticker, sector="Tech", risk=0.04, signal="2024-01-02", entry=None,
      exit_="2024-01-20", outcome=1.0):
    t = {"ticker": ticker, "sector": sector, "risk_pct_of_entry": risk,
         "signal_date": signal, "exit_date": exit_, "outcome_r": outcome,
         "base_volume_ratio": 0.9}
    if entry: t["entry_date"] = entry
    return t

def test_tight_stop_capped_to_sector_not_skipped():
    r = backtest.portfolio_backtest([T("AAA", risk=0.02)])  # desired 50k > 30k cap
    assert r["n_taken"] == 1 and r["n_skipped"] == 0
    pos = r["taken"][0]
    assert pos["notional"] == 30000.0 and pos["risk_amount"] == 600.0 and pos["capped"]

def test_unknown_sector_not_one_shared_bucket():
    r = backtest.portfolio_backtest([T("AAA", sector="UNKNOWN"),
                                     T("BBB", sector="UNKNOWN")])
    assert r["n_taken"] == 2  # 25k each; shared UNKNOWN cap would cap/skip #2
    assert all(not p["capped"] for p in r["taken"])

def test_sector_remainder_too_small_still_skips():
    r = backtest.portfolio_backtest([T("AAA", risk=1000/29500), T("BBB")])
    assert r["n_taken"] == 1
    assert r["skipped"][0]["skip_reason"] == "SECTOR_CAP"

def test_capital_occupied_from_entry_date_not_signal():
    a = T("AAA", signal="2024-01-02", entry="2024-01-03", exit_="2024-01-10")
    b = T("BBB", signal="2024-01-10", entry="2024-01-11", exit_="2024-01-20")
    r = backtest.portfolio_backtest([a, b])
    assert r["n_taken"] == 2 and all(not p["capped"] for p in r["taken"])

def test_run_ticker_entry_stop_target_and_risk_cap():
    bars = []
    for i in range(300):
        price = 100 + i * 0.05
        if i == 250: price = 130.0
        bars.append({"date": f"2024-{(i//28)+1:02d}-{(i%28)+1:02d}", "open": price,
                     "high": price + 0.5, "low": price - 0.5, "close": price,
                     "volume": 3000000 if i == 250 else 1000000})
    trades = backtest.run_ticker("AAA", bars=bars, sector="Tech")
    for tr in [t for t in trades if t.get("status") != "SKIPPED"]:
        assert tr["entry_date"] > tr["signal_date"]
        assert tr["stop"] < tr["entry"] < tr["target"]
        assert 0 < tr["risk_pct_of_entry"] <= 0.08
        assert abs((tr["target"] - tr["entry"]) - 2 * (tr["entry"] - tr["stop"])) < 0.03

import unittest
class TestBacktestSectorStopRisk(unittest.TestCase):
    test_tight_stop = lambda self: test_tight_stop_capped_to_sector_not_skipped()
    test_unknown_sector = lambda self: test_unknown_sector_not_one_shared_bucket()
    test_sector_remainder = lambda self: test_sector_remainder_too_small_still_skips()
    test_entry_date = lambda self: test_capital_occupied_from_entry_date_not_signal()
    test_run_ticker = lambda self: test_run_ticker_entry_stop_target_and_risk_cap()
if __name__ == "__main__": unittest.main()
