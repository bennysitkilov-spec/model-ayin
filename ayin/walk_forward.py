"""Walk-forward (expanding-window) backtest of the Model Ayin breakout rule.

No lookahead: the signal at close of day t uses only bars[:t+1] (via
ayin.backtest.signal_at), entry is the next bar's open, stop is checked
before target on ambiguous days, and each ticker has a cooldown until
its previous trade exits. The rule is fixed (score >= 80, as in
ayin/backtest.py); nothing is fitted on a test year. Each test year is
preceded by a 3-year train/context window, and train trades whose exit
falls inside the test year are purged so train statistics cannot use
test-period outcomes.

Costs: base cost is 0.10% per side (as in ayin/backtest.py), reported
at x1 / x2 / x3 multipliers. Baselines: breakout-only trades (same
entry/stop/target/horizon/costs, no score), SPY buy-and-hold, and an
equal-weight daily-rebalanced (not buy-and-hold) of the fetched universe.

Limitations: survivorship (current universe applied to past years),
Yahoo adjusted prices, gap-through-stop/target fills at that bar's open (as in
ayin/backtest.py), no slippage beyond the cost multiplier, and the
R drawdown is a trade-sequence drawdown (trades overlap across
tickers), not a portfolio equity drawdown.
"""
import csv
import json
import math
import statistics
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from pathlib import Path

from . import data
from .execution import evaluate_trade
from . import indicators as ind
from .backtest import signal_at
from .historical_learning import clean_bars

BASE_COST_PCT = 0.001  # 0.10% per side, same as ayin/backtest.py
COST_MULTIPLIERS = (1, 2, 3)
HORIZON = 20
TEST_YEARS = 5
TRAIN_YEARS = 3


def _simulate(ticker, bars, t, risk, score=None):
    ev = evaluate_trade(bars[t]["date"], risk, bars[t+1:],
        horizon=HORIZON, cost_pct=BASE_COST_PCT)
    if ev["status"] in ("PENDING", "OPEN"):
        return None, t
    if ev["status"] == "SKIPPED":
        return {"ticker": ticker, "signal_date": bars[t]["date"],
            "entry_date": ev["entry_date"], "exit_date": None,
            "entry": round(ev["entry"], 4), "score": score,
            "risk_pct": round(risk / ev["entry"], 5),
            "status": "SKIPPED", "gross_r": None, "cost_r_x1": 0}, t
    exit_i = next(j for j in range(t+1, len(bars))
        if bars[j]["date"] == ev["exit_date"])
    cost_r = 2 * BASE_COST_PCT * ev["entry"] / risk
    return {"ticker": ticker, "signal_date": bars[t]["date"],
        "entry_date": ev["entry_date"], "exit_date": ev["exit_date"],
        "entry": round(ev["entry"], 4), "score": score,
        "risk_pct": round(risk / ev["entry"], 5),
        "status": ev["status"],
        "gross_r": ev["outcome_r"] + cost_r,
        "cost_r_x1": cost_r}, exit_i

def _breakout_risk(bars, t):
    """Risk for the breakout-only baseline, or None if not a breakout."""
    if t < 210:
        return None
    hist = bars[:t + 1]
    price = hist[-1]["close"]
    if price < 5 or (ind.dollar_volume(hist) or 0) < 20e6:
        return None
    ph = ind.prior_high(hist, 20)
    if not ph or price <= ph * 1.005:
        return None
    atr = ind.atr(hist)
    if not atr:
        return None
    risk = max(2 * atr, 0.02 * price)
    return None if risk / price > 0.08 else risk


def _trades_for(ticker, bars, kind):
    trades, t = [], 210
    while t + HORIZON < len(bars):  # full horizon required; truncated trades excluded
        # Exact pre-filter: score >= 80 is impossible without the 35-point
        # breakout component (max without it is 25+20+20=65), and both
        # strategies require price >= 5. This only skips bars that
        # signal_at/_breakout_risk would reject anyway.
        price = bars[t]["close"]
        ph = max(b["high"] for b in bars[t - 20:t]) if t >= 20 else None
        if price < 5 or not ph or price <= ph * 1.005:
            t += 1
            continue
        if kind == "model":
            sig = signal_at(bars, t)
            risk, score = (sig["risk"], sig["score"]) if sig else (None, None)
        else:
            risk, score = _breakout_risk(bars, t), None
        if not risk:
            t += 1
            continue
        trade, exit_i = _simulate(ticker, bars, t, risk, score)
        trades.append(trade)
        t = exit_i + 1  # cooldown: no overlapping trades per ticker
    return trades


def _stats(trades, mult):
    trades=[t for t in trades if t.get("gross_r") is not None]
    if not trades:
        return {"n": 0}
    ordered = sorted(trades, key=lambda x: (x["exit_date"] or "9999-12-31", x["signal_date"], x["ticker"]))
    rs = [x["gross_r"] - mult * x["cost_r_x1"] for x in ordered]
    cum = peak = max_dd = 0.0
    streak = max_streak = 0
    for r in rs:
        cum += r
        peak = max(peak, cum)
        max_dd = max(max_dd, peak - cum)
        streak = streak + 1 if r <= 0 else 0
        max_streak = max(max_streak, streak)
    wins = [r for r in rs if r > 0]
    losses = [r for r in rs if r <= 0]
    return {
        "n": len(rs),
        "expectancy_r": round(statistics.fmean(rs), 4),
        "total_r": round(sum(rs), 2),
        "win_rate": round(len(wins) / len(rs), 4),
        "profit_factor": round(sum(wins) / -sum(losses), 3) if losses and sum(losses) else None,
        "max_drawdown_r": round(max_dd, 2),
        "max_consecutive_losses": max_streak,
        "median_r": round(statistics.median(rs), 4),
        "stdev_r": round(statistics.pstdev(rs), 4) if len(rs) > 1 else 0.0,
    }


def _buy_hold(bars_by_ticker, year):
    """equal-weight daily-rebalanced (not buy-and-hold) return and daily max drawdown for a year."""
    daily = {}
    for bars in bars_by_ticker.values():
        prev = None
        for b in bars:
            if b["date"][:4] == str(year) and prev:
                daily.setdefault(b["date"], []).append(b["close"] / prev - 1)
            if b["date"][:4] <= str(year):
                prev = b["close"]
    if not daily:
        return {"n_days": 0}
    equity = peak = 1.0
    max_dd = 0.0
    for d in sorted(daily):
        equity *= 1 + statistics.fmean(daily[d])
        peak = max(peak, equity)
        max_dd = max(max_dd, 1 - equity / peak)
    return {"return_pct": round((equity - 1) * 100, 2),
            "max_drawdown_pct": round(max_dd * 100, 2), "n_days": len(daily)}


def _fetch(ticker):
    try:
        bars, _audit = clean_bars(data.fetch_bars(ticker, range_="10y"))
        return ticker, bars, None
    except Exception as e:  # noqa: BLE001 - recorded in the report
        return ticker, None, type(e).__name__


def run(tickers, out_dir="output"):
    today = date.today()
    last_complete = today.year - 1
    test_years = list(range(last_complete - TEST_YEARS + 1, last_complete + 1))
    with ThreadPoolExecutor(max_workers=16) as pool:
        fetched = list(pool.map(_fetch, tickers + ["SPY"]))
    bars_by_ticker, errors = {}, []
    for ticker, bars, err in fetched:
        if bars and len(bars) > 260:
            bars_by_ticker[ticker] = bars
        else:
            errors.append({"ticker": ticker, "error": err or "too_few_bars"})
    coverage = len([t for t in tickers if t in bars_by_ticker]) / max(len(tickers), 1)
    if coverage < 0.5:
        raise SystemExit(f"coverage too low: {coverage:.1%} of universe fetched; refusing to report")
    model_trades, breakout_trades = [], []
    for ticker in tickers:
        bars = bars_by_ticker.get(ticker)
        if not bars:
            continue
        model_trades += _trades_for(ticker, bars, "model")
        breakout_trades += _trades_for(ticker, bars, "breakout")
    folds = []
    for year in test_years:
        test = [x for x in model_trades if x["signal_date"][:4] == str(year)]
        train = [x for x in model_trades
                 if year - TRAIN_YEARS <= int(x["signal_date"][:4]) < year
                 and x["exit_date"] and x["exit_date"] and x["exit_date"] < f"{year}-01-01"]  # purge boundary overlap
        base_test = [x for x in breakout_trades if x["signal_date"][:4] == str(year)]
        folds.append({
            "test_year": year,
            "train_years": [year - TRAIN_YEARS, year - 1],
            "train_x1": _stats(train, 1),
            "model": {f"x{m}": _stats(test, m) for m in COST_MULTIPLIERS},
            "breakout_only": {f"x{m}": _stats(base_test, m) for m in COST_MULTIPLIERS},
            "spy_buy_hold": _buy_hold({"SPY": bars_by_ticker["SPY"]}, year) if "SPY" in bars_by_ticker else {"n_days": 0},
            "universe_equal_weight_buy_hold": _buy_hold(
                {t: bars_by_ticker[t] for t in tickers if t in bars_by_ticker}, year),
        })
    oos = [x for x in model_trades if int(x["signal_date"][:4]) in test_years]
    oos_base = [x for x in breakout_trades if int(x["signal_date"][:4]) in test_years]
    spy_compound = math.prod(1 + f["spy_buy_hold"].get("return_pct", 0) / 100 for f in folds)
    ew_compound = math.prod(1 + f["universe_equal_weight_buy_hold"].get("return_pct", 0) / 100 for f in folds)
    result = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "test_years": test_years,
        "train_years_per_fold": TRAIN_YEARS,
        "base_cost_pct_per_side": BASE_COST_PCT * 100,
        "horizon_bars": HORIZON,
        "universe_size": len(tickers),
        "tickers_fetched": len([t for t in tickers if t in bars_by_ticker]),
        "coverage": round(coverage, 4),
        "data_cleaning": "clean_bars: sorted/deduped/finite consistent OHLCV; invalid dropped",
        "errors": errors,
        "folds": folds,
        "pooled_out_of_sample": {
            "model": {f"x{m}": _stats(oos, m) for m in COST_MULTIPLIERS},
            "breakout_only": {f"x{m}": _stats(oos_base, m) for m in COST_MULTIPLIERS},
            "spy_buy_hold_compounded_return_pct": round((spy_compound - 1) * 100, 2),
            "universe_ew_buy_hold_compounded_return_pct": round((ew_compound - 1) * 100, 2),
        },
    }
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "walk_forward_backtest.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    with (out / "walk_forward_trades.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["strategy", "ticker", "signal_date", "entry_date", "exit_date",
                         "entry", "risk_pct", "score", "gross_r", "net_r_x1", "net_r_x2", "net_r_x3"])
        for name, trades in (("model", oos), ("breakout_only", oos_base)):
            for x in sorted(trades, key=lambda z: (z["signal_date"], z["ticker"])):
                writer.writerow([name, x["ticker"], x["signal_date"], x["entry_date"], x["exit_date"],
                                 x["entry"], x["risk_pct"], x["score"], round(x["gross_r"], 4) if x["gross_r"] is not None else "",
                                 *[round(x["gross_r"] - m * x["cost_r_x1"], 4) if x["gross_r"] is not None else "" for m in COST_MULTIPLIERS]])
    (out / "walk_forward_backtest.md").write_text(_markdown(result), encoding="utf-8")
    return result


def _row(label, s):
    if not s.get("n"):
        return f"| {label} | 0 | - | - | - | - | - |"
    pf = s["profit_factor"] if s["profit_factor"] is not None else "-"
    return (f"| {label} | {s['n']} | {s['expectancy_r']:+.3f}R | {s['total_r']:+.1f}R | "
            f"{s['win_rate'] * 100:.1f}% | {pf} | {s['max_drawdown_r']:.1f}R |")


def _markdown(r):
    lines = [
        "# Walk-forward backtest — Model Ayin",
        "",
        f"נוצר: {r['generated_at_utc']} · שנות מבחן (out-of-sample): "
        f"{r['test_years'][0]}-{r['test_years'][-1]} · חלון train/context: "
        f"{r['train_years_per_fold']} שנים לפני כל שנת מבחן",
        f"Universe: {r['tickers_fetched']}/{r['universe_size']} טיקרים נטענו "
        f"({r['coverage'] * 100:.1f}%) · עלות בסיס: {r['base_cost_pct_per_side']:.2f}% לצד · "
        f"אופק: {r['horizon_bars']} ימי מסחר",
        "",
        "## מתודולוגיה (ללא lookahead)",
        "- הסיגנל בסגירת יום t משתמש רק ב-bars[:t+1] (`ayin.backtest.signal_at`, ציון >= 80, כלל קבוע — שום פרמטר לא כוונן על שנת המבחן).",
        "- כניסה בפתיחת היום הבא; סטופ נבדק לפני יעד ביום דו-משמעי (stop-first); cooldown לכל טיקר עד יציאת העסקה הקודמת.",
        "- עסקאות train שיוצאות בתוך שנת המבחן נמחקו (purge) כדי שסטטיסטיקת ה-train לא תשתמש בתוצאות מתקופת המבחן.",
        "- עלויות x1/x2/x3 = מכפלות של 0.10% לצד (כניסה+יציאה), מומרות ל-R לפי מרחק הסטופ.",
        "- Max drawdown ב-R הוא drawdown של רצף העסקאות (עסקאות חופפות בין טיקרים), לא drawdown של תיק.",
        "- מגבלות: survivorship (universe נוכחי על שנים קודמות), מחירי Yahoo מותאמים, gap מעבר לסטופ ממולא בסטופ (כמו ב-`ayin/backtest.py`), אין slippage מעבר למכפלת העלות.",
        "",
        "## תוצאה מצטברת out-of-sample",
        "",
        "| אסטרטגיה | n | Expectancy | Total | Win rate | Profit factor | Max DD (R) |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    pooled = r["pooled_out_of_sample"]
    for m in COST_MULTIPLIERS:
        lines.append(_row(f"Model Ayin, עלויות x{m}", pooled["model"][f"x{m}"]))
    for m in COST_MULTIPLIERS:
        lines.append(_row(f"Baseline: breakout בלבד, עלויות x{m}", pooled["breakout_only"][f"x{m}"]))
    lines += [
        "",
        f"Baseline buy-and-hold מצטבר {r['test_years'][0]}-{r['test_years'][-1]}: "
        f"SPY {pooled['spy_buy_hold_compounded_return_pct']:+.1f}% · "
        f"universe equal-weight {pooled['universe_ew_buy_hold_compounded_return_pct']:+.1f}%",
        "",
        "## לפי שנת מבחן (fold)",
    ]
    for f in r["folds"]:
        lines += [
            "",
            f"### {f['test_year']} (train/context {f['train_years'][0]}-{f['train_years'][1]})",
            "",
            "| אסטרטגיה | n | Expectancy | Total | Win rate | Profit factor | Max DD (R) |",
            "|---|---:|---:|---:|---:|---:|---:|",
            _row("Train/context, עלויות x1", f["train_x1"]),
        ]
        for m in COST_MULTIPLIERS:
            lines.append(_row(f"Model Ayin, עלויות x{m}", f["model"][f"x{m}"]))
        lines.append(_row("Baseline: breakout בלבד, עלויות x1", f["breakout_only"]["x1"]))
        spy, ew = f["spy_buy_hold"], f["universe_equal_weight_buy_hold"]
        if spy.get("n_days"):
            lines.append(f"\nBuy-and-hold {f['test_year']}: SPY {spy['return_pct']:+.1f}% "
                         f"(max DD {spy['max_drawdown_pct']:.1f}%) · universe EW {ew['return_pct']:+.1f}% "
                         f"(max DD {ew['max_drawdown_pct']:.1f}%)")
    if r["errors"]:
        lines += ["", f"טיקרים שלא נטענו: {len(r['errors'])} "
                      f"({', '.join(e['ticker'] for e in r['errors'][:20])})"]
    lines.append("")
    return "\n".join(lines)


if __name__ == "__main__":
    universe = [line.strip() for line in Path("data/universe.txt").read_text(encoding="utf-8").splitlines() if line.strip()]
    res = run(universe)
    print(json.dumps(res["pooled_out_of_sample"], ensure_ascii=False, indent=2))
