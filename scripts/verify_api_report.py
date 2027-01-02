"""Verify scan.json + report.md use all 8 API sources. Prints no keys.

Checks: summary has all 8 sources; top candidates each carry 8 records with
source+available_ts+status; report mentions every source and available_ts;
no env key value appears in either file. Exit 1 on any failure.
Usage: python scripts/verify_api_report.py output/scan.json output/report.md
"""
import json
import os
import sys

SOURCES = ["alphavantage", "finnhub", "fmp", "fred", "massive",
           "tiingo", "tradytics", "twelvedata"]
ENV = ["ALPHAVANTAGE_API_KEY", "FINNHUB_API_KEY", "FMP_API_KEY", "FRED_API_KEY",
       "MASSIVE_API_KEY", "TIINGO_API_KEY", "TRADYTICS_API_KEY", "TWELVEDATA_API_KEY"]


def main():
    args=[a for a in sys.argv[1:] if a!="--quiet"]; quiet="--quiet" in sys.argv[1:]
    scan_path = args[0] if args else "output/scan.json"
    report_path = args[1] if len(args) > 1 else "output/report.md"
    scan_text = open(scan_path, encoding="utf-8").read()
    report = open(report_path, encoding="utf-8").read()
    scan = json.loads(scan_text)
    problems = []
    summary = scan.get("api_sources") or {}
    for source in SOURCES:
        s = summary.get(source)
        if not s:
            problems.append(f"{source}: missing from scan api_sources summary")
            continue
        if not quiet: print(f"{source}: key={s.get('key')} ok={s.get('ok')} na={s.get('na')} "
              f"na_statuses={s.get('na_statuses')} available_ts={s.get('available_ts')} "
              f"calls={s.get('calls_used')}/{s.get('budget')} min_interval_s={s.get('min_interval_s')}")
        if source not in report:
            problems.append(f"{source}: missing from report.md")
    results = scan.get("results") or []
    enriched = [r for r in results
                if any(rec.get("status")=="OK"
                       for rec in r.get("api_sources") or [])]
    if results and not enriched:
        problems.append("no candidate was enriched from the API sources")
    for cand in enriched[:5]:
        recs = cand.get("api_sources") or []
        got = [rec.get("source") for rec in recs]
        if got != SOURCES:
            problems.append(f"{cand.get('ticker')}: api_sources={got}, expected all 8")
        for rec in recs:
            if not rec.get("available_ts") or not rec.get("status"):
                problems.append(f"{cand.get('ticker')}/{rec.get('source')}: "
                                "missing available_ts/status")
    if "available_ts" not in report:
        problems.append("report.md does not mention available_ts")
    for env in ENV:
        value = os.environ.get(env, "").strip()
        if value and (value in scan_text or value in report):
            problems.append(f"{env}: key value leaked into output files")
    if problems:
        print("VERIFY FAILED:")
        for p in problems:
            print("-", p)
        return 1
    if not quiet: print(f"VERIFY OK: 8 sources in scan+report, {len(enriched)} enriched candidates, no keys in output")
    return 0


if __name__ == "__main__":
    sys.exit(main())
