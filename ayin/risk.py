"""Risk engine: position sizing, beta/correlation, portfolio exposure, kill switch.
Quantities are NEVER instructed from unverified holdings: sizing output is a
calculation example until the owner verifies quantity/price with the broker."""
import math, statistics
from . import indicators as ind

def position_size(portfolio_value, entry, stop, risk_pct=0.5):
    if not portfolio_value or not entry or not stop or entry <= stop:
        return {"status": "NA_NO_SOURCE", "note": "need portfolio_value, entry>stop"}
    risk_per_share = entry - stop
    shares = int((portfolio_value * risk_pct / 100) / risk_per_share)
    return {"status": "OK", "calculation_only": True,
            "note": "verify holding quantity with broker before any quantity instruction",
            "risk_pct": risk_pct, "shares": shares,
            "position_value": round(shares * entry, 2),
            "planned_loss": round(shares * risk_per_share, 2),
            "weight_pct": round(100 * shares * entry / portfolio_value, 2)}

def aligned_returns(stock,bench):
 def keyed(bars):
  out={}; seen={}
  for b in bars:
   d=b["date"]; seen[d]=seen.get(d,0)+1
   out[(d,seen[d])]=float(b["close"])
  return out
 sm,bm=keyed(stock),keyed(bench)
 dates=sorted(set(sm)|set(bm)); out=[]
 for a,b in zip(dates,dates[1:]):
  if a in sm and b in sm and a in bm and b in bm:
   out.append((b[0],sm[b]/sm[a]-1,bm[b]/bm[a]-1))
 return out
def _daily_returns(bars):
 out={}; seen={}
 for prev,cur in zip(bars,bars[1:]):
  if prev.get("close") and cur.get("close") and cur.get("date"):
   seen[cur["date"]]=seen.get(cur["date"],0)+1
   out[(cur["date"],seen[cur["date"]])]=cur["close"]/prev["close"]-1
 return out

def beta_correlation(bars, bench_bars, n=126):
    _pairs=aligned_returns(bars,bench_bars)[-n:]
    a=[x for _,x,_ in _pairs]; b=[y for _,_,y in _pairs]
    m=len(a)
    if m < 40:
        return {"status": "NA_NO_SOURCE", "note": "insufficient overlapping history"}
    a, b = a, b  # already date-aligned
    ma, mb = statistics.mean(a), statistics.mean(b)
    cov = sum((x - ma) * (y - mb) for x, y in zip(a, b)) / m
    var_b = sum((y - mb) ** 2 for y in b) / m
    var_a = sum((x - ma) ** 2 for x in a) / m
    corr = cov / math.sqrt(var_a * var_b) if var_a and var_b else None
    return {"status": "OK", "days": m,
            "beta": round(cov / var_b, 2) if var_b else None,
            "correlation": round(corr, 2) if corr is not None else None,
            "ann_vol_pct": round(100 * math.sqrt(var_a) * math.sqrt(252), 1)}

def portfolio_exposure(holdings):
    """holdings: [{ticker, value, sector?, theme?}] owner-supplied, unverified."""
    total = sum(h.get("value") or 0 for h in holdings)
    if not total:
        return {"status": "NA_NO_SOURCE", "note": "no owner-supplied holdings values"}
    by_sector, by_theme = {}, {}
    for h in holdings:
        w = 100 * (h.get("value") or 0) / total
        if h.get("sector"): by_sector[h["sector"]] = by_sector.get(h["sector"], 0) + w
        if h.get("theme"): by_theme[h["theme"]] = by_theme.get(h["theme"], 0) + w
    top = sorted(holdings, key=lambda h: -(h.get("value") or 0))[:5]
    return {"status": "OK", "total_value": round(total, 2), "positions": len(holdings),
            "top5": [{"ticker": h["ticker"], "weight_pct": round(100 * h["value"] / total, 2)}
                     for h in top],
            "sector_weights_pct": {k: round(v, 1) for k, v in sorted(by_sector.items(), key=lambda kv: -kv[1])},
            "theme_weights_pct": {k: round(v, 1) for k, v in sorted(by_theme.items(), key=lambda kv: -kv[1])},
            "note": "owner-supplied values, not broker-verified"}

def kill_switch(price_sources, portfolio_drawdown_pct=None, limits=None):
    """Tiered: data failure / abnormal source gap / loss breach stops entries."""
    limits = limits or {}
    prices = [p for p in price_sources if p]
    reasons = []
    if len(prices) >= 2:
        gap = 100 * (max(prices) / min(prices) - 1)
        if gap > limits.get("max_source_gap_pct", 2.0):
            reasons.append(f"price source gap {gap:.2f}% > limit")
    elif not prices:
        reasons.append("no verified price source")
    if portfolio_drawdown_pct is not None and portfolio_drawdown_pct <= -abs(limits.get("max_drawdown_pct", 10)):
        reasons.append(f"portfolio drawdown {portfolio_drawdown_pct}% breached")
    return {"entries_allowed": not reasons, "reasons": reasons,
            "note": "kill switch stops new entries; exits/monitoring continue"}
