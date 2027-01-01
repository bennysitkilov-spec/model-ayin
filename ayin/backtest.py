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
        risk = sig["risk"]
        # Re-check stop distance at the actual (next-open) entry: a gap down
        # can push risk/entry past the 8% cap validated at signal close.
        if not entry or entry <= 0 or risk <= 0 or risk / entry > 0.08:
            t += 1; continue
        stop, target = entry - risk, entry + 2 * risk
        outcome, exit_i = None, t + horizon
        for i in range(t + 1, t + 1 + horizon):
            if bars[i]["low"] <= stop:
                outcome, exit_i = ((bars[i]["open"] - entry) / risk if i > t + 1 and bars[i]["open"] <= stop else -1.0), i; break
            if bars[i]["high"] >= target:
                outcome, exit_i = ((bars[i]["open"] - entry) / risk if i > t + 1 and bars[i]["open"] >= target else 2.0), i; break
        if outcome is None:
            outcome = (bars[exit_i]["close"] - entry) / risk
        outcome -= 2 * cost_pct * entry / risk
        trades.append({"ticker": ticker, "sector": sector or "UNKNOWN",
                       "risk_pct_of_entry": round(risk / entry, 6),
                       "signal_date": bars[t]["date"], "entry_date": bars[t + 1]["date"],
                       "entry": round(entry, 2), "stop": round(stop, 2), "target": round(target, 2),
                       "outcome_r": round(outcome, 3), "exit_date": bars[exit_i]["date"],
                       "base_volume_ratio": round(sig["base_volume_ratio"], 2) if sig["base_volume_ratio"] else None})
        t = exit_i + 1  # cooldown: no overlapping trades per ticker
    return trades

def _stats(trades):
    if not trades: return {"n": 0}
    rs = [t["outcome_r"] for t in trades]
    return {"n": len(rs), "expectancy_r": round(sum(rs) / len(rs), 3),
            "win_rate": round(sum(r > 0 for r in rs) / len(rs), 3),
            "target_rate": round(sum(r >= 1.9 for r in rs) / len(rs), 3)}

def _entry_date(trade):
    return trade.get("entry_date") or trade["signal_date"]

def purged_split(trades):
    """60/20/20 chronological with purge: train/val trades whose exit crosses
    the next split boundary are dropped (label leakage across boundary)."""
    n = len(trades); a, b = int(n * 0.6), int(n * 0.8)
    if n == 0: return [], [], []
    b1 = trades[a]["signal_date"] if a < n else "9999"
    b2 = trades[b]["signal_date"] if b < n else "9999"
    train = [t for t in trades[:a] if t["exit_date"] < b1]
    val = [t for t in trades[a:b] if t["exit_date"] < b2]
    return train, val, trades[b:]

def run(tickers, cost_pct=0.001, sectors=None, capital=100000.0):
    sectors = sectors or {}
    all_trades, errors = [], []
    for t in tickers:
        try: all_trades += run_ticker(t, cost_pct=cost_pct, sector=sectors.get(t, "UNKNOWN"))
        except Exception as e: errors.append({"ticker": t, "error": type(e).__name__})
    all_trades.sort(key=lambda x: (_entry_date(x), x["ticker"]))
    n = len(all_trades); a, b = int(n * 0.6), int(n * 0.8)
    ptr, pva, pte = purged_split(all_trades)
    unknown = sorted({t for t in tickers if not sectors.get(t) or sectors.get(t) == "UNKNOWN"})
    return {"tickers": len(tickers), "trades": n, "errors": errors,
            "sector_coverage": {"known": len(tickers) - len(unknown), "unknown": len(unknown),
                                "unknown_tickers": unknown[:50]},
            "all": _stats(all_trades), "train60": _stats(all_trades[:a]),
            "val20": _stats(all_trades[a:b]), "test20": _stats(all_trades[b:]),
            "purged": {"train": _stats(ptr), "val": _stats(pva), "test": _stats(pte)},
            "portfolio": {k: v for k, v in portfolio_backtest(all_trades, capital=capital).items()
                          if k not in ("taken", "skipped")},
            "note": "descriptive only; survivorship + current-universe bias; sector is current, not point-in-time"}

def validate_component(trades, key, threshold, higher_better=True):
    """Keep a component only if it improves expectancy on val AND test (purged)."""
    _, val, test = purged_split(trades)
    def sel(ts):
        return [t for t in ts if t.get(key) is not None and
                (t[key] >= threshold if higher_better else t[key] <= threshold)]
    out = {"component": key, "threshold": threshold}
    keep = True
    for name, ts in (("val", val), ("test", test)):
        base, filt = _stats(ts), _stats(sel(ts))
        out[name] = {"base": base, "filtered": filt}
        if not (filt.get("n", 0) >= 10 and filt.get("expectancy_r", -9) > base.get("expectancy_r", 9)):
            keep = False
    out["keep"] = keep
    out["rule"] = "keep only if filtered expectancy > base on BOTH val and test, n>=10 each"
    return out

def portfolio_backtest(trades, capital=100000.0, risk_pct=0.01, max_positions=10,
                       max_sector_pct=0.30, max_dd_pct=15.0):
    """Chronological: 1% risk/trade, sector+capital+count caps, drawdown kill.
    Capital is occupied from entry_date (not signal_date) and freed only for
    entries after exit_date. Notional is capped to the binding sector/capital
    remainder (risk scaled down) instead of skipping tight-stop trades whose
    1%-risk notional exceeds the 30% sector cap; skipped only if the remainder
    is <1% of equity. UNKNOWN sectors bucket per ticker, never as one shared
    sector (run() reports coverage)."""
    equity, peak, max_dd = capital, capital, 0.0
    open_pos, taken, skipped = [], [], []
    for tr in sorted(trades, key=lambda x: (_entry_date(x), x["ticker"])):
        entry_date = _entry_date(tr)
        still = []
        for p in open_pos:
            if p["exit_date"] < entry_date:
                equity += p["pnl"]; peak = max(peak, equity)
                max_dd = max(max_dd, (peak - equity) / peak * 100 if peak else 0)
            else:
                still.append(p)
        open_pos = still
        if max_dd >= max_dd_pct:
            skipped.append({**tr, "skip_reason": "DRAWDOWN_KILL"}); continue
        if len(open_pos) >= max_positions:
            skipped.append({**tr, "skip_reason": "MAX_POSITIONS"}); continue
        risk_frac = tr.get("risk_pct_of_entry") or 0.04
        if risk_frac <= 0:
            skipped.append({**tr, "skip_reason": "INVALID_RISK"}); continue
        sector = tr.get("sector") or "UNKNOWN"
        sector_key = sector if sector != "UNKNOWN" else f"UNKNOWN:{tr['ticker']}"
        sector_used = sum(p["notional"] for p in open_pos if p["sector_key"] == sector_key)
        capital_used = sum(p["notional"] for p in open_pos)
        sector_room = max_sector_pct * equity - sector_used
        capital_room = equity - capital_used
        desired = risk_pct * equity / risk_frac
        notional = min(desired, sector_room, capital_room)
        if notional < 0.01 * equity:
            reason = "SECTOR_CAP" if sector_room <= capital_room else "CAPITAL_CAP"
            skipped.append({**tr, "skip_reason": reason}); continue
        risk_amount = notional * risk_frac
        pos = {**tr, "sector": sector, "sector_key": sector_key,
               "notional": round(notional, 2), "risk_amount": round(risk_amount, 2),
               "capped": notional < desired - 1e-9,
               "pnl": round(tr["outcome_r"] * risk_amount, 2)}
        open_pos.append(pos); taken.append(pos)
    for p in sorted(open_pos, key=lambda x: x["exit_date"]):
        equity += p["pnl"]; peak = max(peak, equity)
        max_dd = max(max_dd, (peak - equity) / peak * 100 if peak else 0)
    return {"capital": capital, "final_equity": round(equity, 2),
            "return_pct": round((equity / capital - 1) * 100, 2) if capital else None,
            "max_drawdown_pct": round(max_dd, 2), "n_taken": len(taken),
            "n_skipped": len(skipped), "n_capped": sum(1 for p in taken if p["capped"]),
            "skip_reasons": {r: sum(1 for s in skipped if s["skip_reason"] == r)
                             for r in sorted({s["skip_reason"] for s in skipped})},
            "taken": taken, "skipped": skipped,
            "limits": {"risk_pct": risk_pct, "max_positions": max_positions,
                       "max_sector_pct": max_sector_pct, "max_dd_pct": max_dd_pct}}
