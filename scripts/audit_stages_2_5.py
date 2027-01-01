"""Audit stages 2-5: validity, ablation B0-B6, horizons, shadow journal.
Audit tooling only; does not change model logic. Writes output/audit_stages_2_5.json
and prints a markdown summary. B4 (news) and live value (forward P/E) have no
point-in-time history in this repo, so they are reported NA, never fabricated.
"""
import csv, json, os, statistics, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from ayin import data, indicators as ind
from ayin.backtest import signal_at, run_ticker, portfolio_backtest, _stats

ROOT = os.path.join(os.path.dirname(__file__), "..")
HORIZONS = [1, 3, 5, 10, 20, 40, 60]
COST = 0.001  # per side, as in backtest

def universe():
    rows = list(csv.DictReader(open(os.path.join(ROOT, "data/universe.csv"))))
    out = []
    for r in rows:
        t = (r.get("ticker") or r.get("symbol") or list(r.values())[0] or "").strip()
        if t:
            out.append((t, r.get("sector") or "UNKNOWN"))
    return out

def components(bars, t):
    hist = bars[:t + 1]; c = ind.closes(hist); price = c[-1]
    if price < 5 or (ind.dollar_volume(hist) or 0) < 20e6:
        return None
    ph, vr, rsi = ind.prior_high(hist, 20), ind.volume_ratio(hist), ind.rsi(c)
    sma20, sma50, sma200, atr = ind.sma(c, 20), ind.sma(c, 50), ind.sma(c, 200), ind.atr(hist)
    if not atr or ph is None or vr is None:
        return None
    risk = max(2 * atr, 0.02 * price)
    if risk / price > 0.08:
        return None
    hi52 = max(b["high"] for b in hist[-252:])
    drawdown = (hi52 - price) / hi52 * 100 if hi52 else 0
    vs200 = (price / sma200 - 1) * 100 if sma200 else 0
    # Point-in-time value proxy only (no current forward P/E): cheaper = deeper
    # drawdown and closer/below SMA200. Transparent audit definition, 0-100.
    value = max(0, min(100, drawdown * 2 + max(0, 20 - vs200)))
    return {"price": price, "risk": risk, "breakout": price > ph * 1.005 and vr >= 1.2,
            "trend": bool(sma20 and sma50 and price > sma20 > sma50),
            "value_proxy": round(value, 1), "rsi": rsi}

def variant_ok(name, comp, bars, t):
    if comp is None:
        return False
    if name == "B1":
        return comp["breakout"]
    if name == "B2":
        return comp["breakout"] and comp["trend"]
    if name == "B3":
        return comp["breakout"] and comp["trend"] and comp["value_proxy"] >= 50
    if name in ("B5", "B6"):
        return signal_at(bars, t) is not None
    return False

def simulate(ticker, sector, bars, name, horizon=20, cost=COST):
    trades, t = [], 210
    while t + horizon < len(bars):
        comp = components(bars, t)
        if not variant_ok(name, comp, bars, t):
            t += 1; continue
        sig = signal_at(bars, t)
        risk = sig["risk"] if sig else comp["risk"]
        entry = bars[t + 1]["open"]
        stop, target = entry - risk, entry + 2 * risk
        outcome, exit_i = None, t + horizon
        for i in range(t + 1, t + 1 + horizon):
            if bars[i]["low"] <= stop:
                outcome, exit_i = ((bars[i]["open"] - entry) / risk
                                   if i > t + 1 and bars[i]["open"] < stop else -1.0), i
                break
            if bars[i]["high"] >= target:
                outcome, exit_i = ((bars[i]["open"] - entry) / risk
                                   if i > t + 1 and bars[i]["open"] > target else 2.0), i
                break
        if outcome is None:
            outcome = (bars[exit_i]["close"] - entry) / risk
        outcome -= 2 * cost * entry / risk
        trades.append({"ticker": ticker, "sector": sector, "signal_date": bars[t]["date"],
                       "entry_date": bars[t + 1]["date"], "entry": round(entry, 2),
                       "risk_pct_of_entry": round(risk / entry, 6),
                       "outcome_r": round(outcome, 3), "exit_date": bars[exit_i]["date"],
                       "signal_index": t})
        t = exit_i + 1
    return trades

def horizon_stats(all_bars, signals):
    out = {}
    for h in HORIZONS:
        rets = []
        for ticker, t in signals:
            bars = all_bars[ticker]
            if t + h < len(bars):
                entry = bars[t + 1]["open"]
                rets.append((bars[t + h]["close"] / entry - 1 - 2 * COST) * 100)
        out[str(h)] = {"n": len(rets),
                       "mean_pct": round(statistics.mean(rets), 3) if rets else None,
                       "median_pct": round(statistics.median(rets), 3) if rets else None,
                       "hit_rate": round(sum(r > 0 for r in rets) / len(rets), 3) if rets else None}
    return out

def shadow_audit():
    def load(p):
        path = os.path.join(ROOT, p)
        if not os.path.exists(path):
            return [], []
        with open(path, newline="") as f:
            r = list(csv.DictReader(f))
            return r, list(r[0].keys()) if r else []
    shadow, sfields = load("journal/shadow.csv")
    decisions, dfields = load("journal/decisions.csv")
    required = ["date", "ticker", "verdict", "composite", "breakout", "value", "news",
                "entry", "stop", "target", "outcome_r", "exit_date"]
    keys = [(r.get("date"), r.get("ticker")) for r in shadow]
    verdicts = {}
    for r in shadow:
        verdicts[r.get("verdict")] = verdicts.get(r.get("verdict"), 0) + 1
    def zero_share(field):
        vals = [r.get(field) for r in shadow if r.get(field) not in (None, "")]
        return round(sum(float(v) == 0 for v in vals) / len(vals), 3) if vals else None
    return {"shadow_rows": len(shadow), "shadow_fields": sfields,
            "missing_required_fields": [f for f in required if f not in sfields],
            "duplicate_date_ticker": len(keys) - len(set(keys)),
            "verdicts": verdicts,
            "dates": sorted({r.get("date") for r in shadow}),
            "value_zero_share": zero_share("value"), "news_zero_share": zero_share("news"),
            "outcome_filled": sum(1 for r in shadow if r.get("outcome_r") not in (None, "")),
            "decisions_rows": len(decisions), "decisions_fields": dfields}

def validity(all_bars):
    checks = {}
    # Proven-bug probe: run() passes sector= to run_ticker.
    try:
        run_ticker("SPY", bars=all_bars.get("SPY", [])[:300], sector="UNKNOWN")
        checks["run_ticker_sector_kwarg"] = "OK"
    except Exception as e:
        checks["run_ticker_sector_kwarg"] = f"FAIL:{type(e).__name__}:{e}"
    # Lookahead probe: mutating future bars must not change signal at t.
    bars = all_bars.get("SPY") or next(iter(all_bars.values()))
    t = len(bars) - 100
    before = signal_at(bars, t)
    mutated = [dict(b) for b in bars]
    for b in mutated[t + 1:]:
        b.update(open=b["open"] * 3, high=b["high"] * 3, low=b["low"] * 3, close=b["close"] * 3)
    checks["lookahead_future_mutation_unchanged"] = (before == signal_at(mutated, t))
    checks["entry"] = "next open (t+1); signal uses bars[:t+1]"
    checks["ambiguous_day"] = "stop checked before target (conservative)"
    checks["costs"] = "2*cost_pct*entry/risk deducted; sensitivity reported"
    checks["survivorship"] = "FAIL: current universe only; delisted names absent"
    checks["prices"] = "Yahoo adjclose ratio applied to OHLC (data.fetch_bars)"
    checks["news_value_pit"] = "FAIL: forward P/E and news are current-only; no PIT history"
    checks["portfolio"] = "portfolio_backtest caps: 10 pos, 30% sector, 15% DD halt, 1% risk"
    return checks

def main():
    uni = universe()
    all_bars, errors = {}, []
    for ticker, _ in uni + [("SPY", "Benchmark")]:
        try:
            bars = data.fetch_bars(ticker, range_="5y")
            if len(bars) > 300:
                all_bars[ticker] = bars
            else:
                errors.append({"ticker": ticker, "error": f"bars={len(bars)}"})
        except Exception as e:
            errors.append({"ticker": ticker, "error": type(e).__name__})
    sectors = dict(uni)
    ablation, horizons, signals_by_variant = {}, {}, {}
    for name in ["B1", "B2", "B3", "B5", "B6"]:
        trades = []
        for ticker, sector in uni:
            if ticker in all_bars:
                trades += simulate(ticker, sector, all_bars[ticker], name)
        trades.sort(key=lambda x: x["signal_date"])
        signals_by_variant[name] = [(x["ticker"], x["signal_index"]) for x in trades]
        ablation[name] = _stats(trades)
        horizons[name] = horizon_stats(all_bars, signals_by_variant[name])
        if name == "B5":
            b5_trades = trades
    ablation["B4"] = {"n": None, "status": "NA_NO_PIT_NEWS_HISTORY"}
    spy = all_bars.get("SPY", [])
    ew = []
    for ticker, _ in uni:
        b = all_bars.get(ticker)
        if b:
            ew.append(b[-1]["close"] / b[210]["close"] - 1)
    ablation["B0"] = {
        "SPY_return_pct_from_bar210": round((spy[-1]["close"] / spy[210]["close"] - 1) * 100, 2) if len(spy) > 210 else None,
        "EW_universe_mean_return_pct_from_bar210": round(statistics.mean(ew) * 100, 2) if ew else None,
        "period": [spy[210]["date"], spy[-1]["date"]] if len(spy) > 210 else None}
    costs = {}
    for cost in [0.0, 0.001, 0.002, 0.003]:
        tr = []
        for ticker, sector in uni:
            if ticker in all_bars:
                tr += simulate(ticker, sector, all_bars[ticker], "B5", cost=cost)
        costs[str(cost)] = _stats(tr)
    portfolio = {k: v for k, v in portfolio_backtest(b5_trades).items()
                 if k not in ("taken", "skipped")}
    result = {"universe_n": len(uni), "fetched_n": len(all_bars), "errors": errors,
              "validity": validity(all_bars), "ablation_horizon20": ablation,
              "horizons_forward_return": horizons, "B5_cost_sensitivity": costs,
              "B5_portfolio": portfolio, "shadow": shadow_audit(),
              "definitions": {
                  "B0": "SPY + equal-weight current universe buy-hold",
                  "B1": "breakout core: close>prior20high*1.005 and volume_ratio>=1.2",
                  "B2": "B1 + price>SMA20>SMA50",
                  "B3": "B2 + PIT value proxy>=50 (drawdown/SMA200, no forward P/E)",
                  "B4": "B3 + news: NA, no point-in-time news history",
                  "B5": "existing backtest signal_at score>=80 (proxy, not full live Ayin)",
                  "B6": "B5 without history: identical, history absent from backtest and live verdict"}}
    os.makedirs(os.path.join(ROOT, "output"), exist_ok=True)
    with open(os.path.join(ROOT, "output/audit_stages_2_5.json"), "w") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
    print(json.dumps(result, indent=2, ensure_ascii=False))

if __name__ == "__main__":
    main()
