from ayin import backtest,journal,scanner
from tests.test_audit_v3 import bars

def test_e2e_fixed_scan_journal_update_backtest(monkeypatch,tmp_path):
    b=bars(); future=[dict(b[-1],date=f"2027-01-{i+1:02d}",open=b[-1]["close"],close=b[-1]["close"]*1.01,high=b[-1]["close"]*1.02,low=b[-1]["close"]*0.99) for i in range(25)]
    monkeypatch.setattr(scanner.data,"fetch_bars",lambda t:b)
    import ayin.api as api
    # real Finnhub /quote wire format, normalized by finnhub_quote to price
    monkeypatch.setattr(api,"finnhub_quote",lambda t:{"price":b[-1]["close"],"open":b[-1]["open"],"high":b[-1]["high"],"low":b[-1]["low"],"prev_close":b[-2]["close"],"change_pct":0.1,"ts":1767225600,"status":"OK","source":"finnhub"})
    monkeypatch.setattr(api,"sec_recent_filings",lambda t:{"status":"OK","filings":[]})
    out=scanner.scan(["AAA"],with_news=True)
    assert out["results"] and out["results"][0]["finnhub"]["price"]==b[-1]["close"]
    r=dict(out["results"][0]); r.setdefault("as_of",b[-1]["date"])
    p=str(tmp_path/"decisions.csv")
    journal.record(r,path=p,shadow_path=str(tmp_path/"shadow.csv"))
    rows=journal._read(p); assert rows and rows[0]["ticker"]=="AAA"
    monkeypatch.setattr(journal.data,"fetch_bars",lambda t:b+future); upd=journal.update_outcomes(path=p)
    assert upd is not None
    trades=backtest.run_ticker("AAA",b+future)
    assert trades and "risk_pct_of_signal_close" in trades[-1]
