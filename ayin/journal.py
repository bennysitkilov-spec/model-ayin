import csv, os, shutil
from datetime import datetime, timezone
from . import data
from .execution import evaluate_trade, ENTRY_RULE
FIELDS=["recorded_at","ticker","as_of","verdict","price","stop",
 "target_2r","breakout_score","value_score","news_score","executed",
 "status","outcome_r","ret_5d","ret_20d","ret_60d","notes",
 "entry_rule","entry_date","entry","exit_date","risk_pct","tier"]
NEW_FIELDS=FIELDS[-6:]
BASE=os.path.join(os.path.dirname(__file__),"..","journal")
DEFAULT=os.path.join(BASE,"decisions.csv")
SHADOW=os.path.join(BASE,"shadow.csv")
def _read(path):
 if not os.path.exists(path): return []
 rows=list(csv.reader(open(path,encoding="utf-8")))
 h=rows[0] if rows else []
 return [{k:(r[h.index(k)] if k in h and h.index(k)<len(r) else r[i] if i<len(r) else "") for i,k in enumerate(FIELDS)} for r in rows[1:] if r]
def _write(path,rows):
  os.makedirs(os.path.dirname(path) or ".",exist_ok=True)
  tmp=str(path)+".tmp";f=open(tmp,"w",newline="",encoding="utf-8")
  w=csv.DictWriter(f,fieldnames=FIELDS); w.writeheader()
  for r in rows: w.writerow({k:r.get(k,"") for k in FIELDS})
  f.close();os.replace(tmp,path);validate_journal(path)
def _tier(result):
 if isinstance(result,dict):
  if "signal_at" in result: return "CORE" if result["signal_at"] else "EXPERIMENTAL"
  result=result.get("verdict")
 return "CORE" if result=="BREAKOUT_CANDIDATE" else "EXPERIMENTAL"
def migrate(path):
 if not os.path.exists(path): return False
 with open(path,encoding="utf-8") as f:
  header=next(csv.reader(f),[])
 if all(k in header for k in FIELDS): return False
 shutil.copy2(path,path+".bak")
 rows=_read(path)
 for r in rows:
  # Old rows entered at signal close: preserve status/outcome with entry_rule=close; update_outcomes skips them, never re-evaluated under next_open.
  if r.get("status")=="OPEN" and not r.get("entry"):
   r["entry"]=r.get("price","");r["entry_date"]=r.get("as_of","");r["entry_rule"]="close"
  r["entry_rule"]=r.get("entry_rule") or "close";r["entry"]=r.get("entry") or r.get("price","");r["entry_date"]=r.get("entry_date") or r.get("as_of","")
  if not r.get("entry_rule"): r["entry_rule"]="close"
  if not r.get("tier"): r["tier"]=_tier(r.get("verdict"))
  if not r.get("risk_pct") and r.get("price") and r.get("stop"):
   try: r["risk_pct"]=round(100*(float(r["price"])-float(r["stop"]))/float(r["price"]),4)
   except Exception: pass
 _write(path,rows); return True
def _blocking(r,row):
 # Block a same-ticker plan only while plausibly open (20 trading days ~=35 calendar). Stale PENDING/OPEN rows (entry_rule=close rows update_outcomes skips, decisions rows never updated) must not block forever.
 if r.get("ticker")!=row["ticker"]: return False
 try: age=(datetime.fromisoformat(str(row["as_of"])[:10])-datetime.fromisoformat(str(r.get("as_of"))[:10])).days
 except Exception: return False
 if age<0 or age>35: return False
 if r.get("exit_date"): return r["exit_date"]>=row["as_of"]
 return r.get("status") in ("PENDING","OPEN")
def record(result,path=None,shadow_path=None,executed=False,notes=""):
 path=path or DEFAULT; shadow_path=shadow_path or SHADOW;migrate(path);migrate(shadow_path)
 pass
 plan=result.get("plan") or {}
 price=result.get("price"); risk=plan.get("risk")
 if risk is None and price and plan.get("stop"):
  risk=float(price)-float(plan["stop"])
 row={k:"" for k in FIELDS}
 row.update(recorded_at=datetime.now(timezone.utc).isoformat(),
  ticker=result.get("ticker"),as_of=result.get("as_of"),
  verdict=result.get("verdict"),price=price,stop=plan.get("stop",""),
  target_2r=plan.get("target_2r",""),executed=int(bool(executed)),
  status="PENDING" if plan else "NO_PLAN",notes=notes,
  entry_rule=ENTRY_RULE,tier=_tier(result))
 if risk and price: row["risk_pct"]=round(100*float(risk)/float(price),4)
 for k,src in (("breakout_score","breakout"),("value_score","value"),
  ("news_score","news")):
  v=result.get(src+"_score",(result.get("scores") or {}).get(src))
  row[k]=v.get("score","") if isinstance(v,dict) else (v or "")
 rows=_read(path)
 if any(r.get("ticker")==row["ticker"] and r.get("as_of")==row["as_of"] and r.get("verdict")==row["verdict"] for r in rows): return row
    # decisions record every signal; cooldown/blocking applies to shadow only
 rows.append(row)
 if os.path.exists(path) and os.path.getsize(path):
  with open(path,"a",newline="",encoding="utf-8") as f: csv.DictWriter(f,fieldnames=FIELDS).writerow({k:row.get(k,"") for k in FIELDS})
 else: _write(path,rows)
 srows=_read(shadow_path)
 active=any(_blocking(r,row) for r in srows)
 if plan and not active:
  srows.append(row); _write(shadow_path,srows)
 return row
def update_outcomes(path=None,cost_pct=0.001):
 path=path or SHADOW; rows=_read(path)
 changed=0; errors=[]
 for r in rows:
  if r.get("status") not in ("PENDING","OPEN") and r.get("ret_5d") and r.get("ret_20d") and r.get("ret_60d"): continue
  if r.get("entry_rule") and r["entry_rule"]!=ENTRY_RULE: continue
  try:
   bars=data.fetch_bars(r["ticker"])
   price=float(r.get("price") or r.get("entry") or 0)
   signal_close=next((float(b["close"]) for b in bars if b["date"]==r.get("as_of")),None)
   # risk_pct is defined on the signal close; bars are split-adjusted, so
   # derive absolute risk from the adjusted signal close (same R, 2:1).
   risk=(signal_close*float(r["risk_pct"])/100 if signal_close and r.get("risk_pct") else (float(r["entry"])*float(r["risk_pct"])/100 if r.get("entry") and r.get("risk_pct") else price-float(r["stop"])))
   ev=evaluate_trade(r["as_of"],risk,bars,cost_pct=cost_pct)
   old=dict(r)
   if old.get("status") not in ("STOP","TARGET_1R","TARGET_2R","CLOSED"): r["status"]=ev["status"]
   r["entry_rule"]=ENTRY_RULE
   if ev["entry"] is not None:
    r["entry_date"]=ev["entry_date"]; r["entry"]=round(ev["entry"],4)
    r["stop"]=round(ev["stop"],4); r["target_2r"]=round(ev["target"],4)
    r["risk_pct"]=round(100*risk/signal_close,4) if signal_close else round(100*risk/ev["entry"],4)
   if ev["exit_date"]:
    r["exit_date"]=ev["exit_date"]
    r["outcome_r"]=round(ev["outcome_r"],4)
   fut=[b for b in bars if b["date"]>r["as_of"]]
   if ev["entry"]:
    for h,k in ((5,"ret_5d"),(20,"ret_20d"),(60,"ret_60d")):
     if len(fut)>=h:
      r[k]=round(100*(fut[h-1]["close"]/ev["entry"]-1),3)
   if r!=old: changed+=1
  except Exception as e:
   errors.append({"ticker":r.get("ticker"),"error":str(e)})
 _write(path,rows) if changed else None
 return {"changed":changed,"errors":errors,"rows":len(rows)}
def summary(path=None):
 all_rows=_read(path or SHADOW);by={}
 for r in all_rows:
  v=r.get("verdict") or "NA";by.setdefault(v,{"n":0,"resolved":0,"expectancy_r":None});by[v]["n"]+=1
  if r.get("outcome_r") not in ("",None): by[v]["resolved"]+=1
 rows=[r for r in _read(path or SHADOW) if r.get("outcome_r") not in ("",None)]
 if not rows: return {"resolved":0,"note":"no resolved shadow signals yet","by_verdict":by}
 rs=[float(r["outcome_r"]) for r in rows]
 return {"resolved":len(rs),"expectancy_r":round(sum(rs)/len(rs),3),
  "win_rate":round(sum(r>0 for r in rs)/len(rs),3),
  "target_2r_rate":round(sum(r["status"]=="TARGET_2R" for r in rows)/len(rows),3),"by_verdict":by}

def validate_journal(path):
 if not os.path.exists(path): return True
 rows=list(csv.reader(open(path,encoding='utf-8')))
 if not rows or rows[0]!=FIELDS: raise ValueError('journal header mismatch')
 for i,r in enumerate(rows[1:],2):
  if len(r)!=len(FIELDS): raise ValueError(f'journal row {i} width {len(r)} != {len(FIELDS)}')
 return True
def r_multiple(entry,exit_price,risk_pct):
 risk=float(entry)*float(risk_pct)/100.0
 return (float(exit_price)-float(entry))/risk if risk else None
