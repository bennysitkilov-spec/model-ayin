# Audit v3 comparison

- main: reverts of 8932cf4 and merge 4e64736 (-m 1); tree equals d7079ed excluding journal/, output/, data/sectors* (verified empty diff; in fact full diff empty).
- fix/audit-v3: cherry-picks b7c8613 and 8932cf4 on reverted main, plus regression-first fixes for the 11 audit-v3 items: workflow duplicate run/cache key, kill switch reads finnhub_quote price (not c), SKIPPED exit_date=None guards in backtest/walk/portfolio, restored 8% signal_at reject, apply_quality_gate wired in scan, journal scores, no auto-migration (old close entry_rule rows unchanged), split risk_pct_of_entry vs risk_pct_of_signal_close (adjusted signal close), new signal only after prior exit_date, CORE from signal_at not verdict, already-ran guard wired into workflow steps.
- Tests: tests/test_audit_v3.py (10 regression tests) and tests/test_e2e_fixed.py (fixed bars, real Finnhub quote format, scan -> journal record/update -> backtest). Full pytest: 73 passed.
- Not merged to main.
