import json, subprocess, sys
from pathlib import Path
import pytest
from ayin import journal, scanner
ROOT=Path(__file__).resolve().parents[1]
SOURCES=["alphavantage","finnhub","fmp","fred","massive","tiingo","tradytics","twelvedata"]
def run_verify(tmp_path,statuses,extra=()):
    cand={"ticker":"AAA","api_sources":[{"source":s,"status":st,"available_ts":"2027-01-01"} for s,st in zip(SOURCES,statuses)]}
    scan=tmp_path/"scan.json"; scan.write_text(json.dumps({"results":[cand],"api_sources":{s:{"status":st} for s,st in zip(SOURCES,statuses)}}))
    out=tmp_path/"output"; out.mkdir(exist_ok=True); (out/"report.md").write_text(" ".join(SOURCES)+" available_ts")
    return subprocess.run([sys.executable,str(ROOT/"scripts/verify_api_report.py"),str(scan),*extra],cwd=tmp_path,text=True,capture_output=True)
def test_verify_fails_only_when_no_candidate_enriched(tmp_path):
    bad=run_verify(tmp_path,["NA_NO_KEY"]*len(SOURCES))
    assert bad.returncode==1 and "enriched" in bad.stdout
    ok=run_verify(tmp_path,["OK"]+["NA_NO_KEY"]*(len(SOURCES)-1))
    assert ok.returncode==0,ok.stdout+ok.stderr
def test_verify_quiet(tmp_path):
    r=run_verify(tmp_path,["OK"]*len(SOURCES),("--quiet",))
    assert r.returncode==0,r.stdout+r.stderr
    assert "finnhub:" not in r.stdout
def result(as_of="2026-03-01",price=100.0):
    return {"ticker":"AAA","as_of":as_of,"verdict":"BREAKOUT_CANDIDATE","price":price,"plan":{"entry":price+1,"stop":price-5,"target_2r":price+10,"risk":5.0},"scores":{"breakout":80,"value":50,"news":0}}
def test_decisions_all_signals_cooldown_shadow_only(tmp_path):
    p=str(tmp_path/"decisions.csv"); s=str(tmp_path/"shadow.csv")
    journal.record(result(),path=p,shadow_path=s)
    journal.record(result("2026-03-02"),path=p,shadow_path=s)
    journal.record(result("2026-03-02"),path=p,shadow_path=s)  # exact rerun: idempotent
    assert len(journal._read(p))==2
    assert len(journal._read(s))==1
def gate(*statuses):
    return scanner.publication_gate([{"kill_switch":{"status":s}} for s in statuses])["publish"]
def test_publication_fails_only_when_all_no_source_or_key():
    assert gate("NA_NO_SOURCE","NA_NO_KEY") is False
    assert gate("NA_NO_SOURCE") is False
    assert gate("NA_NO_SOURCE","NA_MARKET_OPEN") is True
    assert gate("NA_NO_DATA") is True
    assert gate("OK","NA_NO_SOURCE") is True
    assert gate("BLOCKED","OK") is False
    assert scanner.publication_gate([])["publish"] is True
def test_split_risk_pct_from_adjusted_signal_close_same_2r(tmp_path,monkeypatch):
    p=str(tmp_path/"decisions.csv"); s=str(tmp_path/"shadow.csv")
    journal.record(result(),path=p,shadow_path=s)  # signal close 100, risk 5 = 5%
    bars=[{"date":"2026-03-01","open":50,"high":51,"low":49,"close":50,"volume":1},
          {"date":"2026-03-02","open":50,"high":56,"low":49,"close":55,"volume":1}]
    monkeypatch.setattr(journal.data,"fetch_bars",lambda t:bars)
    journal.update_outcomes(path=p)
    row=journal._read(p)[0]
    assert float(row["risk_pct"])==pytest.approx(5.0)  # 2.5 / adjusted signal close 50
    assert float(row["outcome_r"])==pytest.approx(1.96)  # 2R target 50+2*2.5=55 minus 2*cost_pct
    assert float(row["target_2r"])==pytest.approx(55.0)
def test_workflows_rebase_current_branch_not_main():
    for name in ("model-ayin-daily.yml","walk-forward-learning.yml"):
        text=(ROOT/".github/workflows"/name).read_text()
        assert "pull --rebase origin main" not in text
        assert 'pull --rebase origin "${{ github.ref_name }}"' in text
