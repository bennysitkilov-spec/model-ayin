import csv
from ayin.execution import evaluate_trade
from ayin import journal
def bar(d,o=100,h=101,l=99,c=100):
 return {"date":d,"open":o,"high":h,"low":l,"close":c,"volume":1000}
def test_pending():
 r=evaluate_trade("2027-01-01",5,[bar("2027-01-01")])
 assert r["status"]=="PENDING" and r["entry"] is None
 assert r["entry_rule"]=="next_open"
def test_skipped():
 assert evaluate_trade("2027-01-01",9,[bar("2027-01-04")])["status"]=="SKIPPED"
 assert evaluate_trade("2027-01-01",8,[bar("2027-01-04")])["status"]=="OPEN"
def test_both_stop_first():
 r=evaluate_trade("2027-01-01",5,[bar("2027-01-04",100,111,94)],cost_pct=0.001)
 assert r["status"]=="STOPPED" and r["stop"]==95 and r["target"]==110
 assert abs(r["outcome_r"]-(-1-2*0.001*100/5))<1e-9
def test_gaps_equal_and_beyond():
 b=[bar("2027-01-04"),bar("2027-01-05",95,96,94,95)]
 r=evaluate_trade("2027-01-01",5,b,cost_pct=0)
 assert r["status"]=="STOPPED" and r["exit"]==95
 b=[bar("2027-01-04"),bar("2027-01-05",110,111,109,110)]
 r=evaluate_trade("2027-01-01",5,b,cost_pct=0)
 assert r["status"]=="TARGET_2R" and r["outcome_r"]==2
 b=[bar("2027-01-04"),bar("2027-01-05",90,91,89,90)]
 assert evaluate_trade("2027-01-01",5,b,cost_pct=0)["outcome_r"]==-2
 b=[bar("2027-01-04"),bar("2027-01-05",115,116,114,115)]
 assert evaluate_trade("2027-01-01",5,b,cost_pct=0)["outcome_r"]==3
def test_timeout_20_incl_entry():
 bars=[bar(f"2027-01-{d:02d}") for d in range(4,24)]
 bars[-1]=bar("2027-01-23",100,101,99,105)
 r=evaluate_trade("2027-01-01",5,bars,cost_pct=0)
 assert r["status"]=="TIMEOUT_20D" and r["exit_date"]=="2027-01-23"
 assert r["outcome_r"]==1
 assert evaluate_trade("2027-01-01",5,bars[:-1],cost_pct=0)["status"]=="OPEN"
def _result(t="AAA",v="BREAKOUT_CANDIDATE"):
 return {"ticker":t,"as_of":"2027-01-01","verdict":v,"price":100,
  "plan":{"entry_ref":100,"stop":95,"target_2r":110,"risk":5}}
def test_journal_fields_cooldown(tmp_path):
 sig=str(tmp_path/"s.csv"); sh=str(tmp_path/"sh.csv")
 journal.record(_result(),path=sig,shadow_path=sh)
 journal.record(_result(),path=sig,shadow_path=sh)
 rows=list(csv.DictReader(open(sh))); assert len(rows)==1
 r=rows[0]
 assert r["status"]=="PENDING" and r["entry_rule"]=="next_open"
 assert r["tier"]=="CORE" and float(r["risk_pct"])==5.0
 assert r["entry_date"]=="" and r["entry"]=="" and r["exit_date"]==""
def test_journal_migration(tmp_path):
 p=tmp_path/"sh.csv"
 new=("entry_rule","entry_date","entry","exit_date","risk_pct","tier")
 old=[f for f in journal.FIELDS if f not in new]
 with open(p,"w",newline="") as f:
  w=csv.DictWriter(f,fieldnames=old); w.writeheader()
  row={k:"" for k in old}
  row.update(ticker="AAA",as_of="2026-12-31",price="100",stop="95")
  row.update(target_2r="110",status="OPEN",verdict="BREAKOUT_CANDIDATE")
  w.writerow(row)
 assert journal.migrate(str(p)) is True
 r=list(csv.DictReader(open(p)))[0]
 assert r["status"]=="OPEN" and r["entry"]=="100" and r["entry_rule"]=="close" and r["price"]=="100"
 bak=(tmp_path/"sh.csv.bak").read_bytes()
 assert journal.migrate(str(p)) is False
 assert (tmp_path/"sh.csv.bak").read_bytes()==bak
from ayin import scanner, risk, sectors
def test_kill_explicit_sources():
 base={"ticker":"AAA","verdict":"BREAKOUT_CANDIDATE","price":100}
 r=scanner.apply_kill_switch(dict(base),None,market_closed=True,has_key=False)
 assert r["verdict"]=="BLOCKED_KILL_SWITCH"
 assert r["kill_switch"]["status"]=="NA_NO_KEY"
 r=scanner.apply_kill_switch(dict(base),{"c":100},market_closed=False,has_key=True)
 assert r["kill_switch"]["status"]=="NA_MARKET_OPEN"
 assert r["verdict"]=="BLOCKED_KILL_SWITCH"
 r=scanner.apply_kill_switch(dict(base),{"c":100.1},market_closed=True,has_key=True)
 assert r["verdict"]=="BREAKOUT_CANDIDATE" and r["kill_switch"]["status"]=="OK"
 r=scanner.apply_kill_switch(dict(base),{"c":110},market_closed=True,has_key=True)
 assert r["verdict"]=="BLOCKED_KILL_SWITCH"
def test_quality_uniform_all_verdicts():
 for v in ("BREAKOUT_CANDIDATE","CHEAP_WATCH","WATCH","BLOCKED_GATES"):
  r={"ticker":"AAA","verdict":v,"price":100,"bars":[bar("2027-01-01")]}
  out=scanner.apply_quality_gate(r,{"passed":False,"reasons":["x"]})
  assert out["verdict"]=="BLOCKED_QUALITY",v
  assert out["quality_gate"]["verdict_before"]==v
def test_beta_union_consecutive_weekend():
 # Fri->Mon is consecutive in union; missing Tue in stock breaks Tue/Wed returns
 dates=["2027-01-01","2027-01-04","2027-01-05","2027-01-06","2027-01-07"]
 bench=[bar(d,c=100+i) for i,d in enumerate(dates)]
 stock=[bar(d,c=100+2*i) for i,d in enumerate(dates) if d!="2027-01-05"]
 pairs=risk.aligned_returns(stock,bench)
 assert [d for d,_,_ in pairs]==["2027-01-04","2027-01-07"]
def test_journal_update_isolated(tmp_path,monkeypatch):
 sig=str(tmp_path/"s.csv"); sh=str(tmp_path/"sh.csv")
 journal.record(_result("AAA"),path=sig,shadow_path=sh)
 journal.record(_result("BBB"),path=sig,shadow_path=sh)
 def fetch(t):
  if t=="AAA": raise RuntimeError("boom")
  return [bar("2027-01-04",100,111,99,110)]
 monkeypatch.setattr(journal.data,"fetch_bars",fetch)
 out=journal.update_outcomes(path=sh)
 rows={r["ticker"]:r for r in csv.DictReader(open(sh))}
 assert rows["AAA"]["status"]=="PENDING"
 assert rows["BBB"]["status"]=="TARGET_2R"
 assert rows["BBB"]["entry_date"]=="2027-01-04"
 assert out["errors"][0]["ticker"]=="AAA"
def test_workflow_contract():
 y=open(".github/workflows/model-ayin-daily.yml").read()
 assert "cancel-in-progress: false" in y
 assert "pytest" in y and "ref: ${{ github.ref }}" in y
 assert "Asia/Jerusalem" in y and "last_run" in y
 assert "|| true" not in y
def test_sector_etf_isolated(monkeypatch):
 def fetch(t):
  if t=="BAD": raise RuntimeError("x")
  return [bar("2027-01-01"),bar("2027-01-04",101,102,100,101)]
 monkeypatch.setattr(scanner.data,"fetch_bars",fetch)
 out=scanner.sector_strength({"BAD":"S1","XLK":"S2"})
 assert out["BAD"]["status"]=="ERROR" and "XLK" in out
