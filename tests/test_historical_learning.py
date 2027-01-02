import csv, math
from ayin.historical_learning import (audit_shadow_journal, bars_as_of, clean_bars,
    cost_scenarios, edge_verdict, purged_walk_forward_split)

def bar(d, close=10.0, volume=1000):
    return {"date": d, "open": close, "high": close+1, "low": close-1, "close": close, "volume": volume}

def test_clean_bars_sorts_dedupes_drops_invalid_and_future():
    bars = [bar("2026-01-03"), bar("2026-01-02"), bar("2026-01-02", 11),
            bar("2026-01-04"), bar("2026-01-01", -1), {**bar("2025-12-31"), "close": math.nan},
            {**bar("2025-12-30"), "high": 5}]
    clean, audit = clean_bars(bars, as_of="2026-01-03")
    assert [b["date"] for b in clean] == ["2026-01-02", "2026-01-03"]
    assert clean[0]["close"] == 11 and audit["duplicate_dates_replaced"] == 1
    assert audit["dropped_after_as_of"] == 1 and audit["dropped_total"] == 4
    assert audit["strictly_increasing_dates"]

def test_bars_as_of_never_sees_future():
    clean, _ = bars_as_of([bar("2026-01-01"), bar("2026-01-02")], "2026-01-01")
    assert [b["date"] for b in clean] == ["2026-01-01"]

def test_purged_split_excludes_labels_crossing_boundary():
    trades = [{"signal_date":"2025-06-01","exit_date":"2025-07-01"},
              {"signal_date":"2025-12-20","exit_date":"2026-01-05"},
              {"signal_date":"2025-12-21","exit_date":None},
              {"signal_date":"2026-02-01","exit_date":"2026-03-01"},
              {"signal_date":"2020-01-01","exit_date":"2020-02-01"}]
    s = purged_walk_forward_split(trades, 2026, train_years=3)
    assert s["counts"] == {"train":1, "test":1, "purged":2}
    assert all(t["exit_date"] < "2026-01-01" for t in s["train"])

def test_costs_x1_x2_x3_same_trades_monotonic():
    trades = [{"gross_r":1.0,"cost_r_x1":0.1}, {"gross_r":-0.5,"cost_r_x1":0.1}]
    c = cost_scenarios(trades)
    assert [c[k]["n"] for k in ("x1","x2","x3")] == [2,2,2]
    assert c["x1"]["expectancy_r"] == 0.15 and c["x2"]["expectancy_r"] == 0.05
    assert c["x3"]["expectancy_r"] == -0.05

def test_edge_verdict_does_not_upgrade_weak_or_zero():
    weak = {k:{"expectancy_r":v} for k,v in (("x1",0.0847),("x2",0.0436),("x3",0.0024))}
    assert edge_verdict(weak).startswith("weak/fragile")
    weak["x3"]["expectancy_r"] = 0
    assert edge_verdict(weak).startswith("no robust edge")

def test_shadow_audit_counts_snapshots_and_violations(tmp_path):
    p = tmp_path / "shadow.csv"
    fields = ["ticker","as_of","entry_rule","status","verdict","executed","recorded_at","entry_date","exit_date","outcome_r"]
    rows = [{"ticker":"AAA","as_of":"2026-12-30","entry_rule":"next_open","status":"OPEN","verdict":"WATCH","executed":"no","recorded_at":"2026-12-30","entry_date":"2026-12-31","exit_date":"","outcome_r":""},
            {"ticker":"AAA","as_of":"2026-12-30","entry_rule":"next_open","status":"OPEN","verdict":"WATCH","executed":"no","recorded_at":"2026-12-29","entry_date":"2026-12-31","exit_date":"","outcome_r":""}]
    with p.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields); w.writeheader(); w.writerows(rows)
    a = audit_shadow_journal(p)
    assert a["rows"] == 2 and a["duplicate_keys"] == 1
    assert a["closed_with_outcome_r"] == 0 and not a["learning_ready"]
    assert a["point_in_time_violations"]["recorded_before_as_of"] == 1
