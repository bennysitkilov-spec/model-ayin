import csv, importlib.util
from ayin.journal import migrate, record, FIELDS
from ayin.scanner import publication_gate

def _result(as_of="2027-01-02"):
    return {"ticker":"AAA","as_of":as_of,"verdict":"BREAKOUT_CANDIDATE","price":100,"stop":95,"target_2r":110,"breakout_score":85,"value_score":50,"news_score":1,"plan":{"stop":95,"target_2r":110,"risk":5}}

def test_verify_workflow_args():
    y=open(".github/workflows/model-ayin-daily.yml").read()
    assert "verify_api_report.py output/scan.json output/report.md" in y

def test_publication_gate_no_candidates_and_market_open():
    assert publication_gate([])["publish"] is True
    assert publication_gate([{"verdict":"WATCH"}])["reason"]=="NO_CANDIDATES"
    assert publication_gate([{"verdict":"BLOCKED_KILL_SWITCH","kill_switch":{"status":"NA_MARKET_OPEN"}}])["publish"] is True
    assert publication_gate([{"verdict":"BLOCKED_KILL_SWITCH","kill_switch":{"status":"BLOCKED"}}])["publish"] is False

def test_migrate_old_journal_keeps_close_entry(tmp_path):
    p=tmp_path/"j.csv"; old=FIELDS[:17]
    row={k:"" for k in old}; row.update(recorded_at="2026-12-24",ticker="AAA",as_of="2026-12-24",verdict="WATCH",price="100",stop="95",target_2r="110",executed="no",status="OPEN")
    with open(p,"w",newline="") as f:
        w=csv.DictWriter(f,fieldnames=old); w.writeheader(); w.writerow(row)
    migrate(str(p)); r=list(csv.DictReader(open(p)))[0]
    assert (r["status"],r["entry_rule"],r["entry_date"],r["entry"])==("OPEN","close","2026-12-24","100")

def test_record_dedup_and_stale_pending_not_permanent(tmp_path):
    p=str(tmp_path/"d.csv"); s=str(tmp_path/"s.csv")
    record(_result("2026-01-01"),path=p,shadow_path=s)
    record(_result("2026-01-01"),path=p,shadow_path=s)
    assert len(list(csv.DictReader(open(p))))==1
    record(_result("2026-01-10"),path=p,shadow_path=s)
    assert len(list(csv.DictReader(open(p))))==2  # decisions all signals; PENDING blocks shadow only
    assert len(list(csv.DictReader(open(s))))==1
    record(_result("2027-01-02"),path=p,shadow_path=s)
    assert len(list(csv.DictReader(open(p))))==3  # stale PENDING must not block forever

def test_build_sectors_zero_never_writes():
    spec=importlib.util.spec_from_file_location("bs","scripts/build_sectors.py"); m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    assert m.should_write(0,0,False,0) is False
    assert m.should_write(0,90,True,0) is False
    assert m.should_write(95,90,True,10) is True

def test_restored_journal_close_rows():
    for path in ("journal/decisions.csv","journal/shadow.csv"):
        rows=list(csv.DictReader(open(path)))
        close=[r for r in rows if r["entry_rule"]=="close"]
        assert len(close)==49 and all(r["entry_date"]==r["as_of"] for r in close)
