import ast,csv
from collections import Counter
from datetime import datetime,timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
import pytest
from ayin import api,data,journal,scanner,sources,walk_forward
ROOT=Path(__file__).resolve().parents[1]
def sig(price=100.0):
 return dict(ticker='AAA',as_of='2027-01-02',price=price,verdict='BREAKOUT_CANDIDATE',score=80,entry=101,stop=95,target=113,risk_pct=5.94,plan=dict(entry=101,stop=95,target_2r=113),reasons=[],gates={})
def test_finnhub(monkeypatch):
 monkeypatch.setenv('FINNHUB_API_KEY','x')
 monkeypatch.setattr(api,'_get_json',lambda url,*a,**k:{'c':100.5})
 q=api.finnhub_quote('AAA');assert q['price']==100.5
 assert scanner.apply_kill_switch(sig(),q,market_closed=True,has_key=True)['kill_switch']['status']=='OK'
 assert scanner.apply_kill_switch(sig(),{'price':103},market_closed=True,has_key=True)['kill_switch']['status']=='BLOCKED'
def test_publication_gate():
 assert scanner.publication_gate([{'kill_switch':{'status':'OK'}}])['publish'] is True
 assert scanner.publication_gate([{'kill_switch':{'status':'BLOCKED'}}])['publish'] is False
 assert scanner.publication_gate([])['publish'] is False
def write_csv(path,header,rows):
 path.parent.mkdir(parents=True,exist_ok=True)
 with path.open('w',newline='',encoding='utf-8') as f:
  w=csv.writer(f);w.writerow(header);w.writerows(rows)
def test_old_journal(tmp_path,monkeypatch):
 monkeypatch.setattr(journal,'DEFAULT',str(tmp_path/'decisions.csv'));monkeypatch.setattr(journal,'SHADOW',str(tmp_path/'shadow.csv'))
 row=['']*23;row[0]='2027-01-02';row[1]='AAA';row[22]='keep-me'
 write_csv(tmp_path/'decisions.csv',journal.FIELDS[:17],[row])
 journal.record(sig())
 rows=list(csv.reader((tmp_path/'decisions.csv').open(encoding='utf-8')))
 assert rows[0]==journal.FIELDS and all(len(r)==23 for r in rows)
 assert any(r[-1]=='keep-me' for r in rows[1:])
 assert list(tmp_path.glob('decisions.csv.bak*'))
def test_wrong_width(tmp_path,monkeypatch):
 monkeypatch.setattr(journal,'DEFAULT',str(tmp_path/'decisions.csv'));monkeypatch.setattr(journal,'SHADOW',str(tmp_path/'shadow.csv'))
 write_csv(tmp_path/'decisions.csv',journal.FIELDS,[['x']*22])
 with pytest.raises(ValueError): journal.validate_journal(tmp_path/'decisions.csv')
def test_verdicts_open_dup(tmp_path,monkeypatch):
 monkeypatch.setattr(journal,'DEFAULT',str(tmp_path/'decisions.csv'));monkeypatch.setattr(journal,'SHADOW',str(tmp_path/'shadow.csv'))
 vs=['BREAKOUT_CANDIDATE','CHEAP_WATCH','WATCH','BLOCKED_QUALITY','BLOCKED_KILL_SWITCH','BLOCKED_GATES','BLOCKED_ENRICHMENT']
 for i,v in enumerate(vs):
  s=sig();s['ticker']=f'T{i}';s['verdict']=v;journal.record(s)
 rows=list(csv.DictReader((tmp_path/'shadow.csv').open(encoding='utf-8')))
 assert {r['verdict'] for r in rows}>=set(vs)
 rows[0]['status']='OPEN'
 with (tmp_path/'shadow.csv').open('w',newline='',encoding='utf-8') as f:
  w=csv.DictWriter(f,fieldnames=journal.FIELDS);w.writeheader();w.writerows(rows)
 s=sig();s['ticker']='T0';s['as_of']='2027-01-03';journal.record(s)
 assert len(list(csv.DictReader((tmp_path/'shadow.csv').open(encoding='utf-8'))))==len(rows)
def bars(n,start='2027-01-04',price=100.0):
 d=datetime.fromisoformat(start).date();out=[]
 while len(out)<n:
  if d.weekday()<5: out.append(dict(date=d.isoformat(),open=price,high=price+1,low=price-1,close=price,volume=1000))
  d+=timedelta(days=1)
 return out
def test_closed_ret20_summary(tmp_path,monkeypatch):
 monkeypatch.setattr(journal,'DEFAULT',str(tmp_path/'decisions.csv'));monkeypatch.setattr(journal,'SHADOW',str(tmp_path/'shadow.csv'))
 row={f:'' for f in journal.FIELDS};row.update(dict(as_of='2027-01-02',ticker='AAA',verdict='BLOCKED_GATES',status='STOP',entry_rule=journal.ENTRY_RULE,entry_date='2027-01-04',entry='100',stop='95',risk_pct='5',target_2r='110',exit_date='2027-01-05'))
 with (tmp_path/'shadow.csv').open('w',newline='',encoding='utf-8') as f:
  w=csv.DictWriter(f,fieldnames=journal.FIELDS);w.writeheader();w.writerow(row)
 monkeypatch.setattr(journal.data,'fetch_bars',lambda t,**k:bars(25,price=110.0));journal.update_outcomes()
 got=list(csv.DictReader((tmp_path/'shadow.csv').open(encoding='utf-8')))[0]
 assert got['ret_20d'] not in ('','NA')
 assert journal.summary()['by_verdict']['BLOCKED_GATES']['n']==1
def test_walk_forward():
 out=walk_forward._stats([dict(status='SKIPPED',exit_date=None,gross_r=None)],1.0)
 assert out['n']==0
def test_sec_empty(monkeypatch):
 monkeypatch.setenv('SEC_USER_AGENT','')
 assert api.sec_user_agent() and sources.sec_user_agent()
def test_partial():
 et=ZoneInfo('America/New_York');bs=[dict(date='2027-01-01',close=1),dict(date='2027-01-04',close=2)]
 assert [b['date'] for b in data.completed_bars(bs,now=datetime(2027,1,4,10,tzinfo=et))]==['2027-01-01']
 assert len(data.completed_bars(bs,now=datetime(2027,1,4,13,5,tzinfo=et),early_close_dates={'2027-01-04'}))==2
 assert len(data.completed_bars(bs,now=datetime(2027,1,4,16,5,tzinfo=et)))==2
def test_split_r():
 assert journal.r_multiple(entry=50,exit_price=55,risk_pct=6.0)==pytest.approx(5/(50*0.06))
def test_no_dup_defs():
 for p in (ROOT/'ayin').glob('*.py'):
  tree=ast.parse(p.read_text(encoding='utf-8'));c=Counter(n.name for n in tree.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)))
  assert not [k for k,v in c.items() if v>1],(p,c)
def test_workflows():
 daily=(ROOT/'.github/workflows/model-ayin-daily.yml').read_text();verify=(ROOT/'.github/workflows/verify.yml').read_text()
 assert 'pull_request' in verify and 'pytest==' in verify and 'pytest==' in daily
 assert 'pull --rebase' in daily and 'output/*.json' in (ROOT/'.gitignore').read_text()
 for text in (daily,verify):
  for line in text.splitlines():
   if 'uses:' in line: assert len(line.rsplit('@',1)[1].strip())>=40,line
