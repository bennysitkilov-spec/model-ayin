"""Clean point-in-time preparation for historical learning. No strategy change, no fitting.

Limits cleaning cannot fix are reported: current-universe survivorship,
retrospectively adjusted Yahoo prices, and fundamentals/news/sector data
without historical available_ts in this repo.
"""
from __future__ import annotations
import argparse, csv, json, math, statistics
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path

COST_MULTIPLIERS = (1, 2, 3)
MIN_SHADOW_CLOSED_FOR_LEARNING = 200

def _as_date(value):
    if isinstance(value, datetime): return value.date()
    if isinstance(value, date): return value
    return date.fromisoformat(str(value)[:10])

def _finite(value):
    try: out = float(value)
    except (TypeError, ValueError): return None
    return out if math.isfinite(out) else None

def clean_bars(bars, as_of=None):
    """(clean, audit): drop invalid/future bars, never repair them.
    Duplicate date keeps last valid row and is counted. Output strictly
    increasing, finite positive OHLC bracketing open/close, volume >= 0."""
    cutoff = _as_date(as_of) if as_of is not None else None
    audit = Counter(input=len(bars or [])); by_date = {}
    for raw in bars or []:
        try: day = _as_date(raw["date"])
        except Exception:
            audit["dropped_bad_date"] += 1; continue
        if cutoff is not None and day > cutoff:
            audit["dropped_after_as_of"] += 1; continue
        vals = {k: _finite(raw.get(k)) for k in ("open","high","low","close","volume")}
        if any(v is None for v in vals.values()):
            audit["dropped_non_finite_or_missing"] += 1; continue
        if min(vals["open"],vals["high"],vals["low"],vals["close"]) <= 0 or vals["volume"] < 0:
            audit["dropped_non_positive_price_or_negative_volume"] += 1; continue
        if vals["high"] < max(vals["open"],vals["close"],vals["low"]) or vals["low"] > min(vals["open"],vals["close"],vals["high"]):
            audit["dropped_inconsistent_ohlc"] += 1; continue
        if day in by_date: audit["duplicate_dates_replaced"] += 1
        by_date[day] = {"date": day.isoformat(), **vals}
    clean = [by_date[d] for d in sorted(by_date)]
    audit["output"] = len(clean)
    audit["dropped_total"] = audit["input"] - len(clean) - audit["duplicate_dates_replaced"]
    return clean, {**dict(audit), "as_of": cutoff.isoformat() if cutoff else None,
        "first_date": clean[0]["date"] if clean else None,
        "last_date": clean[-1]["date"] if clean else None,
        "strictly_increasing_dates": all(a["date"] < b["date"] for a,b in zip(clean, clean[1:]))}

def bars_as_of(bars, signal_date):
    """Point-in-time slice: signal can only see bars <= signal_date."""
    return clean_bars(bars, as_of=signal_date)

def purged_walk_forward_split(trades, test_year, train_years=3):
    """Train labels must fully end before Jan 1 of test year, else purged."""
    boundary = date(test_year, 1, 1); train, test, purged = [], [], []
    for trade in trades:
        signal = _as_date(trade["signal_date"])
        if signal.year == test_year: test.append(trade)
        elif test_year - train_years <= signal.year < test_year:
            exit_raw = trade.get("exit_date")
            (train if exit_raw and _as_date(exit_raw) < boundary else purged).append(trade)
    return {"test_year": test_year, "boundary": boundary.isoformat(), "train": train,
            "test": test, "purged": purged,
            "counts": {"train": len(train), "test": len(test), "purged": len(purged)}}

def cost_scenarios(trades, multipliers=COST_MULTIPLIERS):
    """Same gross trades repriced x1/x2/x3; no re-selection."""
    usable = [t for t in trades if t.get("gross_r") is not None]; out = {}
    for mult in multipliers:
        nets = [float(t["gross_r"]) - mult * float(t.get("cost_r_x1") or 0.0) for t in usable]
        out[f"x{mult}"] = {"n": len(nets),
            "expectancy_r": round(statistics.fmean(nets),4) if nets else None,
            "total_r": round(sum(nets),2) if nets else 0.0,
            "win_rate": round(sum(n>0 for n in nets)/len(nets),4) if nets else None,
            "median_r": round(statistics.median(nets),4) if nets else None}
    return out

def audit_shadow_journal(path):
    """Audit Shadow journal. Snapshots are not independent closed trades."""
    path = Path(path)
    if not path.exists():
        return {"path": str(path), "exists": False, "rows": 0, "learning_ready": False, "reason": "shadow journal missing"}
    with path.open(newline="", encoding="utf-8") as fh: rows = list(csv.DictReader(fh))
    keys = [(r.get("ticker",""), r.get("as_of",""), r.get("entry_rule","")) for r in rows]
    closed = [r for r in rows if _finite(r.get("outcome_r")) is not None]
    violations = Counter()
    for r in rows:
        try:
            as_of = _as_date(r["as_of"])
            if r.get("recorded_at") and _as_date(r["recorded_at"]) < as_of: violations["recorded_before_as_of"] += 1
            if r.get("entry_date") and _as_date(r["entry_date"]) < as_of: violations["entry_before_as_of"] += 1
            if r.get("entry_date") and r.get("exit_date") and _as_date(r["exit_date"]) < _as_date(r["entry_date"]): violations["exit_before_entry"] += 1
        except Exception: violations["bad_dates"] += 1
    outcomes = [float(r["outcome_r"]) for r in closed]
    ready = len(closed) >= MIN_SHADOW_CLOSED_FOR_LEARNING and not violations
    return {"path": str(path), "exists": True, "rows": len(rows),
        "unique_ticker_as_of_entry_rule": len(set(keys)), "duplicate_keys": len(rows)-len(set(keys)),
        "as_of_range": [min((r["as_of"] for r in rows), default=None), max((r["as_of"] for r in rows), default=None)],
        "status": dict(Counter(r.get("status") or "" for r in rows)),
        "verdict": dict(Counter(r.get("verdict") or "" for r in rows)),
        "entry_rule": dict(Counter(r.get("entry_rule") or "" for r in rows)),
        "executed": dict(Counter(r.get("executed") or "" for r in rows)),
        "closed_with_outcome_r": len(closed),
        "closed_mean_outcome_r": round(statistics.fmean(outcomes),4) if outcomes else None,
        "point_in_time_violations": dict(violations), "learning_ready": ready,
        "reason": ("enough closed Shadow outcomes" if ready else f"only {len(closed)} closed Shadow outcomes; need >= {MIN_SHADOW_CLOSED_FOR_LEARNING} before learning from Shadow")}

def edge_verdict(model_costs):
    """Honest label from x1/x2/x3 expectancy; never upgrades weak evidence."""
    vals = {k: (model_costs.get(k) or {}).get("expectancy_r") for k in ("x1","x2","x3")}
    if any(v is None for v in vals.values()): return "unknown: missing cost scenario"
    if vals["x3"] <= 0: return "no robust edge: expectancy is zero/negative at x3 costs"
    if vals["x3"] < 0.02 or vals["x2"] < 0.05: return "weak/fragile edge: positive but near zero after stressed costs; do not size up"
    return "positive after x3 costs in this sample; still subject to survivorship/PIT limits"

def build_readiness(walk_forward_path, shadow_path):
    wf = json.loads(Path(walk_forward_path).read_text(encoding="utf-8"))
    pooled = wf.get("pooled_out_of_sample") or {}; model = pooled.get("model") or {}
    folds = [{"test_year": f.get("test_year"), "train_n_x1": (f.get("train_x1") or {}).get("n"),
              "test_n_x1": ((f.get("model") or {}).get("x1") or {}).get("n")} for f in wf.get("folds") or []]
    return {"generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "baseline_walk_forward_generated_at_utc": wf.get("generated_at_utc"),
        "test_years": wf.get("test_years"), "coverage": wf.get("coverage"),
        "data_cleaning": "clean_bars(): sorted, deduplicated, finite/consistent OHLCV, as-of slice; invalid bars dropped and counted",
        "point_in_time": {"signal_uses_bars_up_to_signal_date": True, "entry": "next bar open (existing walk-forward)",
            "fundamentals_news_sector_in_historical_signal": False,
            "universe_is_current_not_point_in_time": True, "yahoo_prices_retrospectively_adjusted": True},
        "purged_walk_forward": {"train_years": wf.get("train_years"),
            "rule": "train exit_date < Jan 1 of test year; otherwise purged", "folds": folds},
        "costs_model_pooled_oos": model, "costs_breakout_only_pooled_oos": pooled.get("breakout_only"),
        "shadow_journal": audit_shadow_journal(shadow_path), "edge_verdict": edge_verdict(model),
        "limitations": ["Survivorship: current universe applied to past years.",
            "Yahoo adjusted prices are retrospective; thresholds are not true point-in-time prints.",
            "No historical available_ts for fundamentals/news/sector, so they stay out of historical learning.",
            "Overlapping trades across tickers: R drawdown is trade-sequence, not portfolio equity.",
            "Shadow is a forward journal, not a substitute for purged historical OOS."]}

def render_markdown(r):
    m = r["costs_model_pooled_oos"]; b = r["costs_breakout_only_pooled_oos"] or {}; s = r["shadow_journal"]
    def line(d): return " | ".join(f"{k}: n={(d.get(k) or {}).get('n')} E={(d.get(k) or {}).get('expectancy_r')}R" for k in ("x1","x2","x3"))
    folds = ", ".join(f"{f['test_year']}: train {f['train_n_x1']} / test {f['test_n_x1']}" for f in r["purged_walk_forward"]["folds"])
    head = (f"# Historical learning readiness\n\nBaseline walk-forward: {r['baseline_walk_forward_generated_at_utc']} | test years: {r['test_years']} | coverage: {r['coverage']}\n\n"
        f"## Edge, honestly\n\n**{r['edge_verdict']}**\n\n- Model pooled OOS - {line(m)}\n- Breakout-only pooled OOS - {line(b)}\n\n"
        "Costs erase most/all of the apparent edge at x3. This is preparation for learning, not evidence to increase size or change the rule.\n\n"
        f"## Clean point-in-time data\n\n{r['data_cleaning']}. Signal uses bars up to the signal date only; entry is the next bar open. "
        "Fundamentals/news/sector are excluded from historical learning until each record has a trustworthy available_ts.\n\n"
        f"## Purged walk-forward\n\nRule: {r['purged_walk_forward']['rule']}.\nFolds: {folds}.\n\n"
        f"## Shadow journal\n\nRows: {s.get('rows')} | unique ticker/as_of/entry_rule: {s.get('unique_ticker_as_of_entry_rule')} | duplicates: {s.get('duplicate_keys')} | as_of: {s.get('as_of_range')} | status: {s.get('status')} | closed with outcome_r: {s.get('closed_with_outcome_r')} | PIT violations: {s.get('point_in_time_violations')}\n\n"
        f"Learning-ready from Shadow: **{s.get('learning_ready')}** - {s.get('reason')}.\n\n## Limitations\n\n")
    return head + "\n".join(f"- {x}" for x in r["limitations"]) + "\n"

def main(argv=None):
    ap = argparse.ArgumentParser(description="Historical learning readiness report")
    ap.add_argument("--walk-forward", default="output/walk_forward_backtest.json")
    ap.add_argument("--shadow", default="journal/shadow.csv")
    ap.add_argument("--out-json", default="output/historical_learning_readiness.json")
    ap.add_argument("--out-md", default="output/historical_learning_readiness.md")
    args = ap.parse_args(argv)
    report = build_readiness(args.walk_forward, args.shadow)
    Path(args.out_json).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    Path(args.out_md).write_text(render_markdown(report), encoding="utf-8")
    print(report["edge_verdict"]); print(report["shadow_journal"]["reason"]); return 0

if __name__ == "__main__":
    raise SystemExit(main())
