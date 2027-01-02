# Historical learning readiness

Baseline walk-forward: 2027-01-01T15:17:49+00:00 | test years: [2022, 2023, 2024, 2025, 2026] | coverage: 0.9808

## Edge, honestly

**weak/fragile edge: positive but near zero after stressed costs; do not size up**

- Model pooled OOS - x1: n=5230 E=0.0847R | x2: n=5230 E=0.0436R | x3: n=5230 E=0.0024R
- Breakout-only pooled OOS - x1: n=10977 E=0.0554R | x2: n=10977 E=0.0134R | x3: n=10977 E=-0.0285R

Costs erase most/all of the apparent edge at x3. This is preparation for learning, not evidence to increase size or change the rule.

## Clean point-in-time data

clean_bars(): sorted, deduplicated, finite/consistent OHLCV, as-of slice; invalid bars dropped and counted. Signal uses bars up to the signal date only; entry is the next bar open. Fundamentals/news/sector are excluded from historical learning until each record has a trustworthy available_ts.

## Purged walk-forward

Rule: train exit_date < Jan 1 of test year; otherwise purged.
Folds: 2022: train 2973 / test 618, 2023: train 2583 / test 1198, 2024: train 2743 / test 1286, 2025: train 3091 / test 1065, 2026: train 3496 / test 1063.

## Shadow journal

Rows: 51 | unique ticker/as_of/entry_rule: 51 | duplicates: 0 | as_of: ['2026-12-24', '2026-12-31'] | status: {'OPEN': 37, 'STOPPED': 12, 'PENDING': 2} | closed with outcome_r: 12 | PIT violations: {}

Learning-ready from Shadow: **False** - only 12 closed Shadow outcomes; need >= 200 before learning from Shadow.

## Limitations

- Survivorship: current universe applied to past years.
- Yahoo adjusted prices are retrospective; thresholds are not true point-in-time prints.
- No historical available_ts for fundamentals/news/sector, so they stay out of historical learning.
- Overlapping trades across tickers: R drawdown is trade-sequence, not portfolio equity.
- Shadow is a forward journal, not a substitute for purged historical OOS.
