# Audit fix report — fix/audit-d7079ed

Base: d7079edc657f04c6ec2593ecfe75132dd1c18689. No merge to main, no visibility change, no journal migration applied to main.

| Step | Proven | Fixed | Waiting/unchecked |
|---|---|---|---|
| 3.1 kill two sources final | enrich only blocked when Finnhub quote present | apply_kill_switch: NA_NO_KEY/NA_MARKET_OPEN/NA_NO_SOURCE block, market-closed only comparison | live Finnhub key/market-open run unchecked |
| 3.2 quality uniform | quality only BREAKOUT/BLOCKED_GATES | all verdicts -> BLOCKED_QUALITY, verdict_before recorded | verdict-count delta on live scan unchecked (no frozen scan) |
| 3.3 one exit fn | journal/backtest/walk duplicated; walk gap equal missed | ayin/execution.evaluate_trade shared; next-open, risk/open>8% SKIPPED, adjusted stop/target, entry-day intraday, later gap fill open incl equal, stop-first, horizon20 incl entry, cost 2*cost*entry/risk, PENDING/OPEN, cooldown | frozen-bar rerun unchecked: bars cache not in repo |
| 3.4 journal schema | old OPEN used signal close | entry_rule/entry_date/entry/exit_date/risk_pct/tier; migrate() backup+idempotent+preserve price, old OPEN->PENDING; code only, not applied to main journal | owner approval for main migration |
| 3.5 beta | returns intersected by date, gap-spanning returns | aligned_returns union dates, consecutive-in-union only, weekend Fri->Mon counts | - |
| 3.6 reliability | journal ticker failure aborted update; sector ETF failure aborted | per-ticker and per-ETF isolation; candidates pass only via select/enrich gates | live daily run unchecked |
| 3.7 workflow | unittest, no concurrency/ref, push ||true, UTC date | pytest, concurrency cancel-in-progress:false, checkout ref, Asia/Jerusalem date, last_run date+commit guard written only in commit step after daily success, push HEAD:ref_name loud | two parallel workflow runs unchecked (not triggered; would scan/push) |

## Regression tests first
tests/test_audit_plan.py added before fixes (failed: execution missing etc.), covering pending/skipped/gap equal+beyond/both/timeout/journal fields+migration+isolation/kill/quality/beta/workflow/sector isolation.
pytest before: 49 passed (baseline). After: 4 errors in 0.40s.

## Baseline frozen checksums (data/output/journal at d7079ed)
```
391ecccca9766f80eab6f62f8736a48d6156923687670674ed0918616ddfed99  data/portfolio.txt
3104f4aca463385fe1694ce18cd0f31674b2b2b15617b7e3370f6435e8bc851f  data/sectors.json
f973a77c69a4db472a7e34182c47731c5740e51c3d11939d9df94337d5516101  data/sectors_coverage.md
d1f28bb6b33759f0568ea47472190352430799ac8ab52ed12aa52eebb8f47a99  data/universe.txt
cbdc598c9a31f4c9cc29237255e6441aed6ceaf5b6dfb69149f080ec663fcfbe  output/walk_forward_backtest.json
17b812ea53129a7b293b4cfd5e9752e45081f694a5563bb2476df99a0f9aa6e7  output/walk_forward_backtest.md
1d4133558512a7c91e5fad7a42c29d026a7d004f8cad5d2165ddbbe111063a5e  output/walk_forward_learning.json
da14358394961e7dbb6778f89988dd2cad9affcaab42f92c2fe77491a9fd9e62  output/walk_forward_learning.md
6638f2ff556885e85657d738a77632c68eba1b156cd2d99c626868923a021bf2  output/walk_forward_learning_report.md
3620cb1d3ce5df92745ebb3f406d7946f0e16bf54e502f4c841720e1fafb2eec  output/walk_forward_trades.csv
7bc63a8a38166b87c069382e38e05ee599c7201db79d6d441744b1f8ea2f1ff8  journal/decisions.csv
a4eb471dc16ae8875dfbf9b9596aad73f9d7f4f0760da70aafcb33d42b6595a9  journal/shadow.csv
```
## Baseline walk-forward/portfolio (output/walk_forward_backtest.json)
```json
{
 "model": {
  "x1": {
   "n": 5230,
   "expectancy_r": 0.0847,
   "total_r": 442.95,
   "win_rate": 0.444,
   "profit_factor": 1.165,
   "max_drawdown_r": 134.48,
   "max_consecutive_losses": 32,
   "median_r": -0.359,
   "stdev_r": 1.2356
  },
  "x2": {
   "n": 5230,
   "expectancy_r": 0.0436,
   "total_r": 227.87,
   "win_rate": 0.438,
   "profit_factor": 1.081,
   "max_drawdown_r": 192.5,
   "max_consecutive_losses": 32,
   "median_r": -0.3975,
   "stdev_r": 1.2356
  },
  "x3": {
   "n": 5230,
   "expectancy_r": 0.0024,
   "total_r": 12.79,
   "win_rate": 0.4304,
   "profit_factor": 1.004,
   "max_drawdown_r": 250.63,
   "max_consecutive_losses": 32,
   "median_r": -0.4419,
   "stdev_r": 1.2357
  }
 },
 "breakout_only": {
  "x1": {
   "n": 10977,
   "expectancy_r": 0.0554,
   "total_r": 607.6,
   "win_rate": 0.434,
   "profit_factor": 1.103,
   "max_drawdown_r": 323.07,
   "max_consecutive_losses": 77,
   "median_r": -0.6425,
   "stdev_r": 1.245
  },
  "x2": {
   "n": 10977,
   "expectancy_r": 0.0134,
   "total_r": 147.32,
   "win_rate": 0.4287,
   "profit_factor": 1.024,
   "max_drawdown_r": 364.04,
   "max_consecutive_losses": 77,
   "median_r": -0.6813,
   "stdev_r": 1.2453
  },
  "x3": {
   "n": 10977,
   "expectancy_r": -0.0285,
   "total_r": -312.96,
   "win_rate": 0.4222,
   "profit_factor": 0.951,
   "max_drawdown_r": 486.73,
   "max_consecutive_losses": 77,
   "median_r": -0.7182,
   "stdev_r": 1.2457
  }
 },
 "spy_buy_hold_compounded_return_pct": 62.8,
 "universe_ew_buy_hold_compounded_return_pct": 115.26
}
```
After comparison: NOT rerun on frozen bars — bar cache is not in the repo (data/cache absent) and live Yahoo fetch would not be the frozen dataset. Trades/skipped/expectancy x1/x2/x3/portfolio return/DD after therefore unchecked; do not compare live rerun to baseline.

## Separate checks (report only, not changed)
- Drawdown MTM: portfolio DD is settled-exit based; MTM DD unchecked.
- Purged leakage, sector sample 50, ticker order 100, news executive, stop threshold: unchecked, owner decision for stop threshold.

## Diff (excluding output/journal)
```
.github/workflows/model-ayin-daily.yml  |  19 +++-
 ayin/backtest.py                        |  41 ++++----
 ayin/journal.py                         | 176 ++++++++++++++++++--------------
 ayin/risk.py                            |  29 ++++--
 ayin/scanner.py                         |  71 ++++++++++---
 ayin/walk_forward.py                    |  53 +++++-----
 tests/test_backtest_sector_stop_risk.py |   2 +-
 tests/test_regressions.py               |   2 +-
 8 files changed, 241 insertions(+), 152 deletions(-)
 M .github/workflows/model-ayin-daily.yml
 M ayin/backtest.py
 M ayin/journal.py
 M ayin/risk.py
 M ayin/scanner.py
 M ayin/walk_forward.py
 M tests/test_backtest_sector_stop_risk.py
 M tests/test_regressions.py
?? ayin/execution.py
?? tests/test_audit_plan.py
```
