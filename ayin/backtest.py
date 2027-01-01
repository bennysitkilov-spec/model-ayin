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

def run_ticker(ticker, bars=None, cost_pct=0.001, horizon=20):
    bars = bars if bars is not None else data.fetch_bars(ticker, range_="5y")
    trades, t = [], 210
    while t + horizon < len(bars):
        sig = signal_at(bars, t)
        if not sig:
            t += 1; continue
        entry = bars[t + 1]["open"]; risk = sig["risk"]
        stop, target = entry - risk, entry + 2 * risk
        outcome, exit_i = None, t + horizon
        for i in range(t + 1, t + 1 + horizon):
            if bars[i]["low"] <= stop: outcome, exit_i = ((bars[i]["open"] - entry) / risk if i > t + 1 and bars[i]["open"] < stop else -1.0), i; break
            if bars[i]["high"] >= target: outcome, exit_i = ((bars[i]["open"] - entry) / risk if i > t + 1 and bars[i]["open"] > target else 2.0), i; break
        if outcome is None:
            outcome = (bars[exit_i]["close"] - entry) / risk
        outcome -= 2 * cost_pct * entry / risk
        trades.append({"ticker": ticker, "signal_date": bars[t]["date"],
                       "entry": round(entry, 2), "outcome_r": round(outcome, 3),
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

def run(tickers, cost_pct=0.001):
    all_trades, errors = [], []
    for t in tickers:
        try: all_trades += run_ticker(t, cost_pct=cost_pct)
        except Exception as e: errors.append({"ticker": t, "error": type(e).__name__})
    all_trades.sort(key=lambda x: x["signal_date"])
    n = len(all_trades)
    train, valid, test = all_trades[:int(n * .6)], all_trades[int(n * .6):int(n * .8)], all_trades[int(n * .8):]
    dry = [t for t in test if t["base_volume_ratio"] is not None and t["base_volume_ratio"] <= 0.70]
    return {"all": _stats(all_trades), "train_60": _stats(train),
            "validation_20": _stats(valid), "test_20_out_of_sample": _stats(test),
            "test_base_dryup_le_0.70": _stats(dry), "errors": errors,
            "trades": all_trades,
            "falsification": "Reject component if test expectancy improvement <0.10R or n<200/arm"}
