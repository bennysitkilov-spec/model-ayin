import copy, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from ayin import backtest, scanner

def R(t, verdict, p0="OK", b=90, v=50):
    return {"ticker": t, "verdict": verdict, "gates": {"P0": p0}, "scores": {"breakout": b, "value": v}}

def test_candidate_selection_backfill_before_enrichment():
    rs=[R("A","BREAKOUT_CANDIDATE",p0="BLOCK x"),R("B","NO_SIGNAL"),R("C","WATCH"),R("D","BREAKOUT_CANDIDATE")]
    assert [r["ticker"] for r in scanner.select_candidates(rs,2)]==["D","C"]

def test_network_failure_does_not_kill_scan():
    orig_a, orig_f = scanner.analyze, scanner.api_sources.fred_macro
    scanner.analyze=lambda t, **k: R(t,"WATCH")
    scanner.api_sources.fred_macro=lambda: (_ for _ in ()).throw(ConnectionError("down"))
    try:
        out=scanner.scan(["AAA"], enrich_top=0)
    finally:
        scanner.analyze, scanner.api_sources.fred_macro = orig_a, orig_f
    assert out["results"] and out["macro_fred"]["status"]=="NA_NETWORK"

def bars(n=260, start=50.0, step=0.15, vol=2_000_000):
    out=[]; p=start
    for i in range(n):
        p+=step; out.append({"date":f"2025-{(i//28)%12+1:02d}-{i%28+1:02d}","open":p-0.05,"high":p+0.3,"low":p-0.3,"close":p,"volume":vol})
    out[-1].update(close=p*1.03, high=p*1.04, volume=vol*3)
    return out

def test_integration_quality_history_kill():
    r=scanner.analyze("TEST", bars=bars(), fundamentals={"forward_pe":10,"spread_pct":0.1}, news={"score":3,"status":"OK","items":[]})
    assert {"quality","history","kill_switch"} <= set(r), r.keys()
    os.environ["AYIN_KILL_SWITCH"]="1"
    try:
        r2=scanner.analyze("TEST", bars=bars(), fundamentals={"forward_pe":10,"spread_pct":0.1}, news={"score":3,"status":"OK","items":[]})
    finally:
        del os.environ["AYIN_KILL_SWITCH"]
    if r["verdict"]=="BREAKOUT_CANDIDATE":
        assert r2["verdict"]=="BLOCKED_KILL_SWITCH", r2["verdict"]

def test_lookahead_mutation_invariance():
    bs=bars(300); t=250
    base=backtest.signal_at(bs,t)
    mutated=copy.deepcopy(bs)
    for b in mutated[t+1:]: b.update(open=9999,high=9999,low=1,close=9999,volume=10**12)
    assert backtest.signal_at(mutated,t)==base
    assert backtest.signal_at(bs[:t+1],t)==base  # truncation invariance
    # entry is next open, never signal-day close
    trades=backtest.run_ticker("TEST", bars=bs)
    for tr in trades:
        assert tr["entry_date"]>tr["signal_date"] and tr["exit_date"]>=tr["entry_date"]

def T(ticker, sig, exit_, r, sector="Tech"):
    return {"ticker":ticker,"signal_date":sig,"exit_date":exit_,"outcome_r":r,"sector":sector,"risk_pct_of_entry":0.04}

def test_portfolio_capital_positions_sector_drawdown():
    trades=[T("A","2026-01-01","2026-01-20",-1),T("B","2026-01-02","2026-01-20",2),T("C","2026-01-03","2026-01-20",2)]
    out=backtest.portfolio_backtest(trades, capital=100000, max_positions=1)
    assert out["n_taken"]==1 and out["skipped"][0]["skip_reason"]=="MAX_POSITIONS"
    out=backtest.portfolio_backtest(trades, capital=100000, max_positions=10, max_sector_pct=20)
    assert any(s["skip_reason"]=="SECTOR_CAP" for s in out["skipped"])
    out=backtest.portfolio_backtest([T("A","2026-01-01","2026-01-02",-20),T("B","2026-01-03","2026-01-20",2)], capital=100000, max_drawdown_pct=15)
    assert out["skipped"][0]["skip_reason"]=="DRAWDOWN_KILL" and out["max_drawdown_pct"]>=15
    assert out["final_equity"]<100000

def test_independent_validation_010r():
    base=[T(f"B{i}","2026-01-01","2026-01-20",0.0) for i in range(200)]
    comp=[T(f"C{i}","2026-01-01","2026-01-20",0.10) for i in range(200)]
    assert backtest.validate_component(base,comp)["passed"]
    assert not backtest.validate_component(base,comp[:199])["passed"]
    weak=[{**c,"outcome_r":0.09} for c in comp]
    assert not backtest.validate_component(base,weak)["passed"]
    assert not backtest.validate_component(base,base)["passed"]  # overlap
    assert not backtest.validate_component(base,comp,train_end="2026-06-01")["passed"]

def test_shadow_journal_all_signals_not_only_top():
    src=open("main.py").read()
    assert src.count('for r in out["results"]:')>=2 and 'for r in shown:' not in src

def test_audit_p1_p2_blocking():
    r = scanner.analyze("TEST", bars=bars(), fundamentals={"forward_pe": 10, "spread_pct": 0.1}, news={"status": "NA_NO_SOURCE", "items": [], "score": 0})
    assert r["gates"]["P2"].startswith("BLOCK") and r["verdict"] == "BLOCKED_GATES", r
    r = scanner.analyze("TEST", bars=bars(), fundamentals={}, news={"status": "OK", "items": [], "score": 0})
    assert r["gates"]["P1"].startswith("BLOCK") and r["verdict"] == "BLOCKED_GATES", r

def test_audit_enrichment_fail_closed():
    orig = (scanner.analyze, scanner.api_sources.enrich_candidates, scanner.api_sources.fred_macro)
    calls = [0]
    def fake(t, **k):
        calls[0] += 1
        if calls[0] > 1: raise ConnectionError("down")
        return R(t, "WATCH")
    scanner.analyze = fake
    scanner.api_sources.enrich_candidates = lambda rs, top: {"status": "OK"}
    scanner.api_sources.fred_macro = lambda: {"status": "OK"}
    try:
        out = scanner.scan(["AAA"], enrich_top=1)
    finally:
        scanner.analyze, scanner.api_sources.enrich_candidates, scanner.api_sources.fred_macro = orig
    r = out["results"][0]
    assert r["verdict"] == "BLOCKED_ENRICHMENT" and r["gates"]["P1"].startswith("BLOCK"), r

def test_audit_kill_switch_two_sources():
    r = scanner.analyze("TEST", bars=bars(), fundamentals={"forward_pe": 10, "spread_pct": 0.1}, news={"status": "OK", "items": [], "score": 0}, cfg={"price_sources": [1000.0]})
    assert r["kill_switch"]["entries_allowed"] is False and r["verdict"] == "BLOCKED_KILL_SWITCH", r

def test_audit_shadow_gap_loss():
    import tempfile
    from ayin import journal
    orig = journal.data.fetch_bars
    journal.data.fetch_bars = lambda t, **k: [{"date": "2026-01-02", "open": 80, "high": 85, "low": 75, "close": 82, "volume": 1}]
    try:
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "shadow.csv")
            with open(p, "w", newline="") as f:
                f.write("ticker,as_of,price,stop,target_2r,status,outcome_r\nTEST,2026-01-01,100,90,120,OPEN,\n")
            journal.update_outcomes(p); rows = list(__import__("csv").DictReader(open(p)))
    finally:
        journal.data.fetch_bars = orig
    assert rows[0]["status"] == "STOPPED" and float(rows[0]["outcome_r"]) < -1.9, rows

def test_audit_beta_date_alignment():
    from ayin import risk
    sb, bb, sp, bp = [], [], 100.0, 100.0
    for i in range(80):
        d = f"2025-{i//28+1:02d}-{i%28+1:02d}"
        if i:
            r = 0.01 if i % 2 else -0.01; bp *= 1 + r; sp *= 1 + 2 * r
        sb.append({"date": d, "close": sp}); bb.append({"date": d, "close": bp})
    bb += [{"date": f"2026-01-{i+1:02d}", "close": 1000.0 if i % 2 else 10.0} for i in range(20)]
    out = risk.beta_correlation(sb, bb)
    assert out["status"] == "OK" and out["beta"] > 1.8, out

def test_audit_cache_filename():
    import json, tempfile
    from ayin import data
    orig = (data.CACHE, data._get)
    payload = json.dumps({"chart": {"result": [{"timestamp": [1700000000], "indicators": {"quote": [{"open": [1], "high": [1], "low": [1], "close": [1], "volume": [1]}]}}]}}).encode()
    with tempfile.TemporaryDirectory() as d:
        data.CACHE = d; data._get = lambda url: payload
        try:
            assert data.fetch_bars("../BRK/B")
        finally:
            data.CACHE, data._get = orig
        names = os.listdir(d)
        assert len(names) == 1 and os.path.isfile(os.path.join(d, names[0])) and "/" not in names[0], names

if __name__ == "__main__":
    for name,fn in sorted(list(globals().items())):
        if name.startswith("test_"): fn(); print("PASS",name)
    print("ALL REGRESSION TESTS PASSED")
