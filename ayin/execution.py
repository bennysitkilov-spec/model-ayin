"""Single entry/exit rule: journal, backtest, walk-forward."""
ENTRY_RULE="next_open"
def evaluate_trade(signal_date,risk,bars,horizon=20,cost_pct=0.001):
 base={"status":"PENDING","entry_rule":ENTRY_RULE,"entry_date":None,
  "entry":None,"stop":None,"target":None,"exit_date":None,
  "exit":None,"outcome_r":None,"reason":"awaiting_entry"}
 if not risk or risk<=0:
  return {**base,"status":"SKIPPED","reason":"invalid_risk"}
 future=sorted([b for b in bars if b["date"]>signal_date],
  key=lambda b:b["date"])
 if not future: return base
 entry=float(future[0]["open"]); stop=entry-risk; target=entry+2*risk
 base.update(entry_date=future[0]["date"],entry=entry,stop=stop,target=target)
 if risk/entry>0.08:
  return {**base,"status":"SKIPPED","reason":"risk_over_8pct_of_open"}
 def close(status,bar,price):
  out=(price-entry)/risk-2*cost_pct*entry/risk
  return {**base,"status":status,"exit_date":bar["date"],
   "exit":price,"outcome_r":out,"reason":status.lower()}
 for i,bar in enumerate(future[:horizon]):
  o,h,l=float(bar["open"]),float(bar["high"]),float(bar["low"])
  if i>0 and o<=stop: return close("STOPPED",bar,o)
  if i>0 and o>=target: return close("TARGET_2R",bar,o)
  if l<=stop: return close("STOPPED",bar,stop)
  if h>=target: return close("TARGET_2R",bar,target)
 if len(future)>=horizon:
  bar=future[horizon-1]
  return close("TIMEOUT_20D",bar,float(bar["close"]))
 return {**base,"status":"OPEN","reason":"awaiting_exit"}
