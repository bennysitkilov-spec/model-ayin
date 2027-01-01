"""Decision journal + Shadow Portfolio. Every signal recorded, executed or not.
Outcome: +2R before -1R within 20 trading days; also 5/20/60d returns. Costs included."""
import csv, os
from datetime import datetime, timezone
from . import data

FIELDS = ["recorded_at", "ticker", "as_of", "verdict", "price", "stop", "target_2r",
          "breakout_score", "value_score", "news_score", "executed", "status",
          "outcome_r", "ret_5d", "ret_20d", "ret_60d", "notes"]
DEFAULT = os.path.join(os.path.dirname(__file__), "..", "journal", "decisions.csv")
SHADOW = os.path.join(os.path.dirname(__file__), "..", "journal", "shadow.csv")

def _append(path, row):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    exists = os.path.exists(path)
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if not exists: w.writeheader()
        w.writerow({k: row.get(k, "") for k in FIELDS})

def record(result, executed="no", path=DEFAULT, shadow_path=SHADOW):
    plan = result.get("plan") or {}
    row = {"recorded_at": datetime.now(timezone.utc).isoformat(),
           "ticker": result["ticker"], "as_of": result.get("as_of"),
           "verdict": result["verdict"], "price": result.get("price"),
           "stop": plan.get("stop"), "target_2r": plan.get("target_2r"),
           "breakout_score": result["scores"].get("breakout"),
           "value_score": result["scores"].get("value"),
           "news_score": result["scores"].get("news"),
           "executed": executed, "status": "OPEN" if plan else "NO_PLAN"}
    for p in (path, shadow_path):
        dup = any(x["ticker"] == row["ticker"] and x["as_of"] == str(row["as_of"])
                  and x["verdict"] == row["verdict"] for x in _read(p))
        if not dup:
            _append(p, row)
    return row

def _read(path):
    if not os.path.exists(path): return []
    with open(path, encoding="utf-8") as f: return list(csv.DictReader(f))

def update_outcomes(path=SHADOW, cost_pct=0.001):
    """Resolve OPEN rows against bars after as_of. Stop assumed hit first if both same day."""
    rows = _read(path); changed = 0
    for row in rows:
        if row["status"] != "OPEN" or not row["stop"]:
            continue
        bars = [b for b in data.fetch_bars(row["ticker"]) if b["date"] > row["as_of"]]
        if not bars: continue
        entry, stop, target = float(row["price"]), float(row["stop"]), float(row["target_2r"])
        risk = entry - stop
        for horizon, key in ((5, "ret_5d"), (20, "ret_20d"), (60, "ret_60d")):
            if len(bars) >= horizon:
                row[key] = round((bars[horizon - 1]["close"] / entry - 1 - 2 * cost_pct) * 100, 2)
        for i, b in enumerate(bars[:20]):
            if b["low"] <= stop:
                _exit = min(stop, float(b.get("open") or stop)); row.update(status="STOPPED", outcome_r=round((_exit - entry) / risk - 2 * cost_pct * entry / risk, 3)); break
            if b["high"] >= target:
                row.update(status="TARGET_2R", outcome_r=round(2 - 2 * cost_pct * entry / risk, 3)); break
        else:
            if len(bars) >= 20:
                r = (bars[19]["close"] - entry) / risk - 2 * cost_pct * entry / risk
                row.update(status="TIMEOUT_20D", outcome_r=round(r, 3))
        changed += 1
    if rows:
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS); w.writeheader(); w.writerows(rows)
    return {"rows": len(rows), "checked": changed,
            "resolved": sum(r["status"] in ("STOPPED", "TARGET_2R", "TIMEOUT_20D") for r in rows)}

def summary(path=SHADOW):
    rows = [r for r in _read(path) if r.get("outcome_r") not in ("", None)]
    if not rows: return {"resolved": 0, "note": "no resolved shadow signals yet"}
    rs = [float(r["outcome_r"]) for r in rows]
    return {"resolved": len(rs), "expectancy_r": round(sum(rs) / len(rs), 3),
            "win_rate": round(sum(r > 0 for r in rs) / len(rs), 3),
            "target_2r_rate": round(sum(r["status"] == "TARGET_2R" for r in rows) / len(rows), 3)}
