import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from ayin import indicators as ind, scanner, backtest, journal, api, report as report_mod

def make_bars(n=260, start=100.0, step=0.05, vol=2_000_000):
    bars, p = [], start
    for i in range(n):
        p += step
        bars.append({"date": f"2026-01-{(i%28)+1:02d}", "open": p, "high": p+0.5,
                     "low": p-0.5, "close": p, "volume": vol})
    return bars

def test_indicators():
    bars = make_bars(); c = ind.closes(bars)
    assert ind.sma(c, 20) is not None and ind.rsi(c) == 100.0 and ind.atr(bars) > 0

def test_scanner_gates_and_plan():
    bars = make_bars()
    bars[-1] = {**bars[-1], "close": bars[-2]["close"] + 3, "high": bars[-2]["close"] + 3.2,
                "volume": 6_000_000}
    r = scanner.analyze("TEST", bars=bars,
                        fundamentals={"forward_pe": 12.0, "sector": "Tech", "market_cap": 5e9},
                        news={"status": "OK", "items": [], "score": 1})
    assert r["gates"]["P0"] == "OK" and r["scores"]["breakout"] >= 80, r
    assert r["plan"] and r["plan"]["target_2r"] > r["price"] > r["plan"]["stop"]
    assert r["verdict"] in ("BREAKOUT_CANDIDATE", "CHEAP_WATCH", "WATCH")

def test_scanner_blocks_illiquid():
    r = scanner.analyze("TEST", bars=make_bars(vol=1000),
                        fundamentals={}, news={"status": "OK", "items": [], "score": 0})
    assert r["gates"]["P0"].startswith("BLOCK")

def test_backtest_no_lookahead_shape():
    bars = make_bars(400)
    for i in range(300, 400):  # breakout zone with volume
        bars[i]["volume"] = 5_000_000
    trades = backtest.run_ticker("TEST", bars=bars)
    assert isinstance(trades, list)
    for t in trades: assert t["exit_date"] >= t["signal_date"]

def test_journal_shadow(tmp_path=None):
    import tempfile
    d = tempfile.mkdtemp()
    r = {"ticker": "TEST", "as_of": "2026-01-01", "verdict": "WATCH", "price": 100,
         "plan": {"stop": 95, "target_2r": 110},
         "scores": {"breakout": 80, "value": 50, "news": 1}}
    journal.record(r, path=f"{d}/j.csv", shadow_path=f"{d}/s.csv")
    journal.record(r, path=f"{d}/j.csv", shadow_path=f"{d}/s.csv")  # dedupe
    assert len(open(f"{d}/s.csv").readlines()) == 2
    assert os.path.exists(f"{d}/j.csv") and os.path.exists(f"{d}/s.csv")
    assert journal.summary(f"{d}/s.csv")["resolved"] == 0

if __name__ == "__main__":
    test_indicators(); test_scanner_gates_and_plan(); test_scanner_blocks_illiquid()
    test_backtest_no_lookahead_shape(); test_journal_shadow()
    assert api.api_status()["sec_edgar"] == "no_key"
    md = report_mod.build({"results": [], "errors": []}, {}, {"resolved": 0}, api.api_status())
    assert "מודל ע" in md and "אין איתות" in md
    print("ALL TESTS PASS")
