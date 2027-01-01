"""Walk-forward backtest of the breakout rule. No lookahead:
signal uses bars[:t+1], entry = next open, stop-first on ambiguous days,
costs both sides, per-ticker cooldown, chronological 60/20/20 split.
Limitations: survivorship (current universe), Yahoo adjusted prices, no slippage beyond cost_pct."""
from . import data, indicators as ind

def signal_at(bars, t):
    """Breakout score at close of day t using only data up to t."""
    if t < 210: return None
    hist = bars[:t + 1]; c = ind.closes(hist); price = c[-1]
    if price < 5 or (ind.dollar_volume(hist) or 0) < 20e6: return None
    ph, vr, rsi = ind.prior_high(hist, 20), ind.volume_ratio(hist), ind.rsi(c)
    sma20, sma50, atr = ind.sma(c, 20), ind.sma(c, 50), ind.atr(hist)
    score = 0
    if ph is not None and price > ph * 1.005: score += 35
    if vr is not None and vr >= 1.5: score += 25
    elif vr is not None and vr >= 1.2: score += 10
    if sma20 is not None and sma50 is not None and price > sma20 > sma50: score += 20
    if rsi is not None and 55 <= rsi <= 75: score += 20
    if score < 80 or not atr: return None
    risk = max(2 * atr, 0.02 * price)
    if risk / price > 0.08: return None
    return {"score": score, "risk": risk, "base_volume_ratio": ind.base_volume_ratio(hist)}

def run_ticker(ticker, bars=None, cost_pct=0.001, horizon=20, sector="UNKNOWN"):
    bars = bars if bars is not None else data.fetch_bars(ticker, range_="5y")
    trades, t = [], 210
    while t + horizon < len(bars):
        sig = signal_at(bars, t)
        if not sig:
            t += 1; continue
        entry = bars[t + 1]["open"]
        risk = sig["risk"]; stop, target = entry - risk, entry + 2 * risk
            pass  # stop/target defined before any gap check (was NameError)
        stop, target = entry - risk, entry + 2 * risk
        outcome, exit_i = None, t + horizon
        for i in range(t + 1, t + 1 + horizon):
            if bars[i]["low"] <= stop: outcome, exit_i = ((bars[i]["open"] - entry) / risk if i > t + 1 and bars[i]["open"] < stop else -1.0), i; break
            if bars[i]["high"] >= target: outcome, exit_i = ((bars[i]["open"] - entry) / risk if i > t + 1 and bars[i]["open"] > target else 2.0), i; break
        if outcome is None:
            outcome = (bars[exit_i]["close"] - entry) / risk
        outcome -= 2 * cost_pct * entry / risk
        trades.append({"ticker": ticker, "sector": sector, "risk_pct_of_entry": round(risk/entry,6) if entry else None, "signal_date": bars[t]["date"],
                       "signal_date": bars[t]["date"], "entry": round(entry, 2), "outcome_r": round(outcome, 3),
                       "exit_date": bars[exit_i]["date"],
                       "base_volume_ratio": round(sig["base_volume_ratio"], 2)
                       if sig["base_volume_ratio"] else None})
        t = exit_i + 1  # cooldown: no overlapping trades per ticker
    return trades

def _stats(trades):
    if not trades: return {"n": 0}
    rs = [t["outcome_r"] for t in trades]
    return {"n": len(rs), "expectancy_r": round(sum(rs) / len(rs), 3),
            "win_rate": round(sum(r > 0 for r in rs) / len(rs), 3),
            "target_rate": round(sum(r >= 1.9 for r in rs) / len(rs), 3)}

def run(tickers, cost_pct=0.001, sectors=None, capital=100000.0):
    all_trades, errors = [], []
    for t in tickers:
        try: all_trades += run_ticker(t, cost_pct=cost_pct, sector=(sectors or {}).get(t, "UNKNOWN"))
        except Exception as e: errors.append({"ticker": t, "error": type(e).__name__})
    all_trades.sort(key=lambda x: x["signal_date"])
    train, valid, test = purged_split(all_trades)
    dry = [t for t in test if t["base_volume_ratio"] is not None and t["base_volume_ratio"] <= 0.70]
    return {"all": _stats(all_trades), "train_60": _stats(train),
            "validation_20": _stats(valid), "test_20_out_of_sample": _stats(test),
            "test_base_dryup_le_0.70": _stats(dry), "errors": errors,
            "trades": all_trades,
            "independent_validation": validate_component([t for t in test if not (t["base_volume_ratio"] is not None and t["base_volume_ratio"] <= 0.70)], dry, train_end=(train[-1]["signal_date"] if train else None)),
            "portfolio": {k: v for k, v in portfolio_backtest(all_trades, capital=capital).items() if k not in ("taken", "skipped")},
            "falsification": "Reject component if independent test expectancy improvement <0.10R or n<200/arm"}

def validate_component(baseline, component, min_n=200, min_improvement_r=0.10, train_end=None):
    """Independent validation: disjoint trade ids, both arms n>=min_n,
    expectancy improvement >=0.10R, and (if given) all dates after train_end."""
    def ids(xs): return {(x.get("ticker"), x.get("signal_date")) for x in xs}
    overlap = ids(baseline) & ids(component)
    reasons = []
    if overlap: reasons.append(f"overlap:{len(overlap)}")
    if len(baseline) < min_n or len(component) < min_n: reasons.append("n<200")
    if train_end and any(x.get("signal_date", "") <= train_end for x in list(baseline)+list(component)):
        reasons.append("not_independent_of_train")
    base = _stats(baseline)["expectancy_r"] if baseline else None
    comp = _stats(component)["expectancy_r"] if component else None
    improvement = None if base is None or comp is None else round(comp - base, 4)
    if improvement is None or improvement < min_improvement_r: reasons.append("improvement<0.10R")
    return {"passed": not reasons, "reasons": reasons, "n_baseline": len(baseline),
            "n_component": len(component), "expectancy_baseline_r": base,
            "expectancy_component_r": comp, "improvement_r": improvement,
            "min_n": min_n, "min_improvement_r": min_improvement_r}

def purged_split(trades):
    """60/20/20 by signal order, purging trades whose exit overlaps next split."""
    ts = sorted(trades, key=lambda x: x["signal_date"])
    n = len(ts); a, b = int(n*0.6), int(n*0.8)
    train, valid, test = ts[:a], ts[a:b], ts[b:]
    if valid: train = [t for t in train if t["exit_date"] < valid[0]["signal_date"]]
    if test: valid = [t for t in valid if t["exit_date"] < test[0]["signal_date"]]
    return train, valid, test

def portfolio_backtest(trades, capital=100000.0, max_positions=10, max_sector_pct=30.0,
                       max_drawdown_pct=15.0, risk_pct=1.0):
    """Capital/positions/sector/drawdown constrained portfolio simulation.
    Exits settle before same-day entries; drawdown breach halts new entries."""
    equity = peak = float(capital); max_dd = 0.0; open_pos = []; taken = []; skipped = []
    def settle(upto):
        nonlocal equity, peak, max_dd, open_pos
        due = [p for p in open_pos if p["exit_date"] <= upto]
        open_pos = [p for p in open_pos if p["exit_date"] > upto]
        for p in sorted(due, key=lambda x: x["exit_date"]):
            equity += p["risk_amount"] * p["outcome_r"]
            peak = max(peak, equity)
            max_dd = max(max_dd, (peak-equity)/peak*100 if peak else 0)
    for t in sorted(trades, key=lambda x: (x["signal_date"], x["ticker"])):
        settle(t["signal_date"])
        dd = (peak-equity)/peak*100 if peak else 0
        if dd >= max_drawdown_pct:
            skipped.append({**t, "skip_reason": "DRAWDOWN_KILL"}); continue
        if len(open_pos) >= max_positions:
            skipped.append({**t, "skip_reason": "MAX_POSITIONS"}); continue
        risk_frac = t.get("risk_pct_of_entry") or 0.04
        risk_amount = equity * risk_pct / 100
        notional = risk_amount / risk_frac if risk_frac > 0 else 0
        sector = t.get("sector", "UNKNOWN")
        sector_exp = sum(p["notional"] for p in open_pos if p.get("sector", "UNKNOWN") == sector)
        total_exp = sum(p["notional"] for p in open_pos)
        if sector_exp + notional > equity * max_sector_pct / 100:
            skipped.append({**t, "skip_reason": "SECTOR_CAP"}); continue
        if total_exp + notional > equity:
            skipped.append({**t, "skip_reason": "CAPITAL_CAP"}); continue
        pos = {**t, "sector": sector, "notional": round(notional, 2), "risk_amount": round(risk_amount, 2)}
        open_pos.append(pos); taken.append(pos)
    settle("9999-12-31")
    return {"capital": capital, "final_equity": round(equity, 2),
            "return_pct": round((equity/capital-1)*100, 3) if capital else None,
            "max_drawdown_pct": round(max_dd, 3), "taken": taken, "skipped": skipped,
            "n_taken": len(taken), "n_skipped": len(skipped),
            "limits": {"max_positions": max_positions, "max_sector_pct": max_sector_pct,
                       "max_drawdown_pct": max_drawdown_pct, "risk_pct": risk_pct}}
