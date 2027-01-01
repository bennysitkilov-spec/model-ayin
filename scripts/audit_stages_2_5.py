"""Audit stages 2-5 fast version. Audit tooling only, no model logic change."""
import csv, json, os, statistics, sys
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from ayin import data
from ayin.backtest import signal_at, run_ticker, portfolio_backtest, _stats
ROOT = os.path.join(os.path.dirname(__file__), "..")
HORIZONS = [1, 3, 5, 10, 20, 40, 60]; COST = 0.001
VARIANTS = ["B1", "B2", "B3", "B5", "B6"]

def universe():
    tickers = [x.strip() for x in open(os.path.join(ROOT, "data/universe.txt")) if x.strip() and not x.startswith("#")]
    try: sectors = json.load(open(os.path.join(ROOT, "data/sectors.json")))
    except Exception: sectors = {}
    return [(t, sectors.get(t) if isinstance(sectors, dict) and isinstance(sectors.get(t), str) else "UNKNOWN") for t in tickers]

def prep(bars):
    n = len(bars); c = [b["close"] for b in bars]; v = [b["volume"] for b in bars]; h = [b["high"] for b in bars]
    def prefix(a):
        p = [0.0]
        for x in a: p.append(p[-1] + x)
        return p
    pc, pv, pd = prefix(c), prefix(v), prefix([c[i] * v[i] for i in range(n)])
    rsi = [None] * n; gains = losses = 0.0
    for i in range(1, 15):
        d = c[i] - c[i-1]; gains += max(d, 0); losses += max(-d, 0)
    ag, al = gains / 14, losses / 14
    for i in range(14, n):
        if i > 14:
            d = c[i] - c[i-1]; ag = (ag * 13 + max(d, 0)) / 14; al = (al * 13 + max(-d, 0)) / 14
        rsi[i] = 50.0 if al == 0 and ag == 0 else 100.0 if al == 0 else 0.0 if ag == 0 else 100 - 100 / (1 + ag / al)
    def tr(i):
        return max(bars[i]["high"] - bars[i]["low"], abs(bars[i]["high"] - c[i-1]), abs(bars[i]["low"] - c[i-1]))
    atr = [None] * n; val = sum(tr(i) for i in range(1, 15)) / 14
    for i in range(14, n):
        if i > 14: val = (val * 13 + tr(i)) / 14
        atr[i] = val
    return {"c": c, "v": v, "h": h, "pc": pc, "pv": pv, "pd": pd, "rsi": rsi, "atr": atr}

def comp_at(bars, P, t):
    c, price = P["c"], P["c"][t]
    if price < 5: return None
    dv = (P["pd"][t+1] - P["pd"][t-19]) / 20
    if dv < 20e6: return None
    ph = max(P["h"][t-20:t]); avgv = (P["pv"][t] - P["pv"][t-20]) / 20
    vr = P["v"][t] / avgv if avgv else None
    sma20 = (P["pc"][t+1] - P["pc"][t-19]) / 20; sma50 = (P["pc"][t+1] - P["pc"][t-49]) / 50; sma200 = (P["pc"][t+1] - P["pc"][t-199]) / 200
    atr, rsi = P["atr"][t], P["rsi"][t]
    if not atr or vr is None: return None
    risk = max(2 * atr, 0.02 * price)
    if risk / price > 0.08: return None
    score = 0.0
    if price > ph * 1.005: score += 35
    elif price > ph * 0.99: score += 18
    score += 20 if vr >= 2 else 15 if vr >= 1.5 else 10 if vr >= 1.2 else 0
    trend = price > sma20 > sma50
    if trend: score += 20
    if rsi is not None:
        if 55 <= rsi <= 70: score += 15
        elif 50 <= rsi <= 75: score += 8
    recent = (P["pv"][t+1] - P["pv"][t-9]) / 10; prior = (P["pv"][t-9] - P["pv"][t-39]) / 30
    bvr = recent / prior if prior else None
    if bvr is not None and bvr <= 0.70: score += 10
    hi52 = max(P["h"][max(0, t-251):t+1]); dd = (hi52 - price) / hi52 * 100 if hi52 else 0
    vs200 = (price / sma200 - 1) * 100 if sma200 else 0
    value = max(0, min(100, dd * 2 + max(0, 20 - vs200)))
    return {"risk": risk, "score": score, "breakout": price > ph * 1.005 and vr >= 1.2, "trend": trend, "value": value}

def ok(name, comp):
    if comp is None: return False
    if name == "B1": return comp["breakout"]
    if name == "B2": return comp["breakout"] and comp["trend"]
    if name == "B3": return comp["breakout"] and comp["trend"] and comp["value"] >= 50
    return comp["score"] >= 80

def simulate_all(ticker, sector, bars):
    P = prep(bars); out = {v: [] for v in VARIANTS}; nxt = {v: 210 for v in VARIANTS}
    for t in range(210, len(bars) - 20):
        comp = comp_at(bars, P, t)
        if comp is None: continue
        for name in VARIANTS:
            if t < nxt[name] or not ok(name, comp): continue
            risk, entry = comp["risk"], bars[t+1]["open"]
            stop, target = entry - risk, entry + 2 * risk; outcome, exit_i = None, t + 20
            for i in range(t+1, t+21):
                if bars[i]["low"] <= stop:
                    outcome, exit_i = ((bars[i]["open"] - entry) / risk if i > t+1 and bars[i]["open"] < stop else -1.0), i; break
                if bars[i]["high"] >= target:
                    outcome, exit_i = ((bars[i]["open"] - entry) / risk if i > t+1 and bars[i]["open"] > target else 2.0), i; break
            if outcome is None: outcome = (bars[exit_i]["close"] - entry) / risk
            gross = outcome; outcome -= 2 * COST * entry / risk
            out[name].append({"ticker": ticker, "sector": sector, "signal_date": bars[t]["date"], "entry_date": bars[t+1]["date"], "entry": round(entry, 2), "risk_pct_of_entry": round(risk / entry, 6), "outcome_r": round(outcome, 3), "gross_r": round(gross, 3), "entry_over_risk": entry / risk, "exit_date": bars[exit_i]["date"], "signal_index": t})
            nxt[name] = exit_i + 1
    return out

def horizon_stats(all_bars, signals):
    out = {}
    for h in HORIZONS:
        rets = [(all_bars[tk][t+h]["close"] / all_bars[tk][t+1]["open"] - 1 - 2*COST) * 100 for tk, t in signals if t + h < len(all_bars[tk])]
        out[str(h)] = {"n": len(rets), "mean_pct": round(statistics.mean(rets), 3) if rets else None, "median_pct": round(statistics.median(rets), 3) if rets else None, "hit_rate": round(sum(r > 0 for r in rets) / len(rets), 3) if rets else None}
    return out

def shadow_audit():
    def load(p):
        path = os.path.join(ROOT, p)
        if not os.path.exists(path): return [], []
        with open(path, newline="") as f:
            r = list(csv.DictReader(f)); return r, list(r[0].keys()) if r else []
    shadow, sfields = load("journal/shadow.csv"); decisions, dfields = load("journal/decisions.csv")
    required = ["date","ticker","verdict","composite","breakout","value","news","entry","stop","target","outcome_r","exit_date"]
    keys = [(r.get("date"), r.get("ticker")) for r in shadow]; verdicts = {}
    for r in shadow: verdicts[r.get("verdict")] = verdicts.get(r.get("verdict"), 0) + 1
    def zs(field):
        vals = [r.get(field) for r in shadow if r.get(field) not in (None, "")]
        return round(sum(float(v) == 0 for v in vals) / len(vals), 3) if vals else None
    return {"shadow_rows": len(shadow), "shadow_fields": sfields, "missing_required_fields": [f for f in required if f not in sfields], "duplicate_date_ticker": len(keys) - len(set(keys)), "verdicts": verdicts, "dates": sorted({r.get("date") for r in shadow}), "value_zero_share": zs("value"), "news_zero_share": zs("news"), "outcome_filled": sum(1 for r in shadow if r.get("outcome_r") not in (None, "")), "decisions_rows": len(decisions), "decisions_fields": dfields}

def validity(all_bars):
    checks = {}
    try:
        run_ticker("SPY", bars=all_bars.get("SPY", [])[:300], sector="UNKNOWN"); checks["run_ticker_sector_kwarg"] = "OK"
    except Exception as e: checks["run_ticker_sector_kwarg"] = f"FAIL:{type(e).__name__}:{e}"
    bars = all_bars.get("SPY") or next(iter(all_bars.values())); t = len(bars) - 100; before = signal_at(bars, t)
    mutated = [dict(b) for b in bars]
    for b in mutated[t+1:]: b.update(open=b["open"]*3, high=b["high"]*3, low=b["low"]*3, close=b["close"]*3)
    checks["lookahead_future_mutation_unchanged"] = (before == signal_at(mutated, t))
    checks.update({"entry": "next open t+1; signal bars[:t+1]", "ambiguous_day": "stop before target", "costs": "2*cost*entry/risk; sensitivity", "survivorship": "FAIL current universe only", "prices": "Yahoo adjclose ratio on OHLC", "news_value_pit": "FAIL forward P/E and news current-only", "portfolio": "caps 10 pos 30% sector 15% DD halt 1% risk"})
    return checks

def main():
    uni = universe()
    def fetch(item):
        ticker, _ = item
        try:
            bars = data.fetch_bars(ticker, range_="5y")
            return ticker, bars if len(bars) > 300 else None, None if len(bars) > 300 else f"bars={len(bars)}"
        except Exception as e: return ticker, None, type(e).__name__
    all_bars, errors = {}, []
    with ThreadPoolExecutor(max_workers=24) as ex:
        for ticker, bars, err in ex.map(fetch, uni + [("SPY", "Benchmark")]):
            if bars: all_bars[ticker] = bars
            else: errors.append({"ticker": ticker, "error": err})
    print(f"fetched {len(all_bars)}/{len(uni)+1}", flush=True)
    trades_by = {v: [] for v in VARIANTS}
    for ticker, sector in uni:
        if ticker in all_bars:
            res = simulate_all(ticker, sector, all_bars[ticker])
            for v in VARIANTS: trades_by[v] += res[v]
    ablation, horizons = {}, {}
    for v in VARIANTS:
        trades_by[v].sort(key=lambda x: x["signal_date"]); ablation[v] = _stats(trades_by[v])
        horizons[v] = horizon_stats(all_bars, [(x["ticker"], x["signal_index"]) for x in trades_by[v]])
    ablation["B4"] = {"n": None, "status": "NA_NO_PIT_NEWS_HISTORY"}
    spy = all_bars.get("SPY", []); ew = [(all_bars[t][-1]["close"]/all_bars[t][210]["close"]-1) for t,_ in uni if t in all_bars]
    ablation["B0"] = {"SPY_return_pct_from_bar210": round((spy[-1]["close"]/spy[210]["close"]-1)*100,2) if len(spy)>210 else None, "EW_universe_mean_return_pct_from_bar210": round(statistics.mean(ew)*100,2) if ew else None, "period": [spy[210]["date"], spy[-1]["date"]] if len(spy)>210 else None}
    costs = {}
    for cost in [0.0, 0.001, 0.002, 0.003]:
        tr = [dict(x, outcome_r=round(x["gross_r"] - 2*cost*x["entry_over_risk"],3)) for x in trades_by["B5"]]; costs[str(cost)] = _stats(tr)
    portfolio = {k: v for k,v in portfolio_backtest(trades_by["B5"]).items() if k not in ("taken","skipped")}
    result = {"universe_n": len(uni), "fetched_n": len(all_bars), "errors": errors, "validity": validity(all_bars), "ablation_horizon20": ablation, "horizons_forward_return": horizons, "B5_cost_sensitivity": costs, "B5_portfolio": portfolio, "shadow": shadow_audit(), "definitions": {"B0":"SPY+EW buy-hold","B1":"breakout core","B2":"B1+trend","B3":"B2+PIT value proxy>=50","B4":"NA no PIT news","B5":"signal_at score>=80 proxy","B6":"B5 no history identical"}}
    os.makedirs(os.path.join(ROOT,"output"), exist_ok=True)
    with open(os.path.join(ROOT,"output/audit_stages_2_5.json"),"w") as f: json.dump(result,f,indent=2,ensure_ascii=False)
    print(json.dumps(result,indent=2,ensure_ascii=False))

if __name__ == "__main__": main()
