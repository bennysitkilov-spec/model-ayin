import json
from pathlib import Path
from ayin import backtest, journal, scanner

def bars(n=260, wide=0.3):
    import datetime; out=[]; price=100.0
    for i in range(n):
        price*=1.003 if i%3 else 0.998
        out.append({"date":str(datetime.date(2025,1,1)+datetime.timedelta(days=i)),"open":price*0.999,"high":price+(wide if i==n-1 else 0.3),"low":price-(wide if i==n-1 else 0.3),"close":price,"volume":3000000 if i==n-1 else 1000000})
    out[-1]["close"]*=1.03; out[-1]["high"]=out[-1]["close"]+wide; out[-1]["open"]=out[-1]["close"]*0.99
    return out

def result(**kw):
    r={"ticker":"AAA","as_of":"2026-03-01","price":100.0,"verdict":"BREAKOUT_CANDIDATE",
       "scores":{"breakout":88,"value":70,"news":2},"breakout_score":88,"value_score":70,"news_score":2,
       "plan":{"entry":101.0,"stop":96.0,"target":111.0,"risk":5.0,"risk_pct":5.0},"signal_at":True}
    r.update(kw); return r

def test_workflow_duplicate_run_key_and_guard_wired():
    y=Path(".github/workflows/model-ayin-daily.yml").read_text()
    assert 'grep -q "^$today " journal/last_run.txt' in y
    assert 'key="$today $GITHUB_SHA"' not in y
    assert y.count("steps.guard.outputs.skip")>=4 and "github.run_id" not in y

def test_kill_reads_price_from_finnhub_quote():
    r={"ticker":"AAA","price":100.0,"verdict":"BREAKOUT_CANDIDATE"}
    r=scanner.apply_kill_switch(r, {"price":90.0,"source":"finnhub","status":"OK"},market_closed=True,has_key=True)
    assert r["verdict"]=="BLOCKED_KILL_SWITCH"

def test_skipped_exit_none_no_crash():
    t={"ticker":"AAA","signal_date":"2026-01-01","entry_date":"2026-01-02","exit_date":None,
       "status":"SKIPPED_ENTRY_GAP","outcome_r":None,"risk_pct_of_entry":5.0}
    assert backtest.purged_split([t])==([],[],[])
    from ayin.walk_forward import _stats; assert _stats([t],1)["n"]==0
    p=backtest.portfolio_backtest([t])
    assert p["taken"]==[] and p["skipped"]

def test_signal_at_restores_8pct_reject():
    b=bars(wide=40)
    assert backtest.signal_at(b,len(b)-1) is None

def test_quality_gate_wired_in_scan(monkeypatch):
    monkeypatch.setattr(scanner.data,"fetch_bars",lambda t: bars())
    import ayin.api as api
    monkeypatch.setattr(scanner,"select_candidates",lambda r,n: r)
    monkeypatch.setattr(api,"finnhub_quote",lambda t: {"price":bars()[-1]["close"],"status":"OK","source":"finnhub"})
    monkeypatch.setattr(api,"sec_recent_filings",lambda t: {"status":"OK","filings":[]})
    monkeypatch.setattr(scanner,"analyze",lambda t,cfg=None,fundamentals=None,news=None: {"ticker":t,"price":bars()[-1]["close"],"scores":{"breakout":88,"value":70},"verdict":"BREAKOUT_CANDIDATE","quality":{"blocking_reasons":["spread_too_wide"]},"gates":{}})
    out=scanner.scan(["AAA"],with_news=True)["results"]
    assert out[0]["verdict"]=="BLOCKED_QUALITY"

def test_journal_scores_recorded(tmp_path):
    p=str(tmp_path/"decisions.csv"); journal.record(result(),path=p,shadow_path=p+".shadow")
    row=journal._read(p)[0]
    assert (row["breakout_score"],row["value_score"],row["news_score"])==("88","70","2")

def test_migration_preserves_old_values_by_field(tmp_path):
    p=tmp_path/"decisions.csv"
    old="recorded_at,ticker,as_of,verdict,price,entry_rule,status,entry,stop,target_2r\n2026-01-01,AAA,2026-01-01,BREAKOUT_CANDIDATE,100,close,OPEN,100,95,110\n"
    p.write_text(old)
    journal.update_outcomes(path=str(p))
    assert p.read_text()==old
    journal.record(result(),path=str(p),shadow_path=str(p)+".shadow")
    rows=journal._read(str(p));assert rows[0]['ticker']=='AAA' and rows[0]['entry']=='100' and rows[0]['status']=='OPEN'

def test_risk_pct_split_adjusted_signal_close():
    b=bars(); trades=backtest.run_ticker("AAA",b+[dict(b[-1],date=f"2027-01-{i+1:02d}",open=b[-1]["close"],close=b[-1]["close"]) for i in range(25)])
    assert trades and abs(trades[-1]["risk_pct_of_signal_close"]-trades[-1]["risk"]/b[-1]["close"])<1e-4
    assert "risk_pct_of_entry" in trades[-1]

def test_new_signal_only_after_prior_exit_date(tmp_path):
    p=str(tmp_path/"decisions.csv")
    journal.record(result(as_of="2026-03-01"),path=p,shadow_path=p+".shadow")
    rows=journal._read(p); rows[0]["exit_date"]="2026-03-10"; rows[0]["status"]="CLOSED"; journal._write(p,rows)
    journal.record(result(as_of="2026-03-10"),path=p,shadow_path=p+".shadow")
    assert len(journal._read(p))==2  # decisions: all signals; cooldown is shadow-only
    assert len(journal._read(p+".shadow"))==1
    journal.record(result(as_of="2026-03-11"),path=p,shadow_path=p+".shadow")
    assert len(journal._read(p))==3

def test_core_from_signal_at_not_verdict(tmp_path):
    p=str(tmp_path/"decisions.csv")
    journal.record(result(signal_at=False),path=p,shadow_path=p+".shadow")
    assert journal._read(p)[0]["tier"]!="CORE"
    p2=str(tmp_path/"d2.csv")
    journal.record(result(verdict="WATCH",signal_at=True),path=p2,shadow_path=p2+".shadow")
    assert journal._read(p2)[0]["tier"]=="CORE"
