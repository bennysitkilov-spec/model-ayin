#!/usr/bin/env python3
"""Model Ayin CLI: scan | sectors | backtest | shadow-update | report
Examples:
  python main.py scan --tickers AAPL,MSFT,HII
  python main.py scan --universe data/universe.txt --top 20
  python main.py backtest --tickers AAPL,MSFT,NVDA
  python main.py shadow-update
"""
import argparse, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ayin import scanner, sectors as sectors_mod, journal, backtest, api, report as report_mod, sources, dossier, data

def load_tickers(args):
    if args.tickers: return [t.strip().upper() for t in args.tickers.split(",") if t.strip()]
    path = args.universe or os.path.join(os.path.dirname(__file__), "data", "universe.txt")
    return [l.strip().upper() for l in open(path) if l.strip() and not l.startswith("#")]

def load_sectors(tickers):
    """Sector map for backtest caps: data/sectors.json if present, else current
    Yahoo sector per ticker (not point-in-time; coverage reported by backtest)."""
    m = sectors_mod.load_sectors(tickers)
    if m: return m
    from concurrent.futures import ThreadPoolExecutor
    def one(t):
        try: return t, data.fetch_fundamentals(t).get("sector")
        except Exception: return t, None
    with ThreadPoolExecutor(max_workers=8) as ex:
        return {t: sectors_mod.normalize_sector(s) for t, s in ex.map(one, tickers) if sectors_mod.normalize_sector(s)}

def main():
    p = argparse.ArgumentParser(description="Model Ayin 2.0 professional multi-source")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("scan", "backtest"):
        s = sub.add_parser(name); s.add_argument("--tickers"); s.add_argument("--universe")
        s.add_argument("--top", type=int, default=20); s.add_argument("--no-news", action="store_true")
        s.add_argument("--record", action="store_true", help="record signals to journal+shadow")
    sub.add_parser("sectors"); sub.add_parser("shadow-update"); sub.add_parser("report")
    sub.add_parser("sources")
    ds = sub.add_parser("dossier"); ds.add_argument("--ticker", required=True)
    ds.add_argument("--portfolio-value", type=float); ds.add_argument("--holdings")
    ds.add_argument("--out"); ds.add_argument("--no-macro", action="store_true")
    d = sub.add_parser("daily"); d.add_argument("--tickers"); d.add_argument("--universe")
    d.add_argument("--top", type=int, default=30); d.add_argument("--out", default="output")
    args = p.parse_args()
    if args.cmd == "sources":
        reg = sources.registry()
        print(json.dumps({"registered_sources": len(reg), "sources": reg,
            "permissions_note": "public no-key endpoints + owner keys in GitHub Secrets/env only; "
            "cannot inherit Muse accounts/browser sessions; no broker passwords"},
            ensure_ascii=False, indent=2)); return
    if args.cmd == "dossier":
        holdings = json.load(open(args.holdings)) if args.holdings else None
        d = dossier.build(args.ticker, portfolio_value=args.portfolio_value,
                          holdings=holdings, with_macro=not args.no_macro)
        if args.out:
            os.makedirs(args.out, exist_ok=True)
            json.dump(d, open(os.path.join(args.out, f"{args.ticker.upper()}-dossier.json"), "w"),
                      ensure_ascii=False, indent=2)
            open(os.path.join(args.out, f"{args.ticker.upper()}-dossier.md"), "w",
                 encoding="utf-8").write(dossier.to_markdown(d))
        print(dossier.to_markdown(d)); return
    if args.cmd == "sectors":
        print(json.dumps(scanner.sector_strength(), ensure_ascii=False, indent=2)); return
    if args.cmd == "shadow-update":
        print(json.dumps({**journal.update_outcomes(), **journal.summary()}, indent=2)); return
    if args.cmd == "report":
        print(json.dumps(journal.summary(), indent=2)); return
    if args.cmd == "daily":
        tickers = load_tickers(args)
        os.makedirs(args.out, exist_ok=True)
        sectors = scanner.sector_strength()
        out = scanner.scan(tickers)
        for r in out["results"]:  # ALL signals to journal+Shadow, not only top
            if r["verdict"] in ("BREAKOUT_CANDIDATE", "CHEAP_WATCH", "WATCH", "BLOCKED_QUALITY", "BLOCKED_KILL_SWITCH", "BLOCKED_GATES", "BLOCKED_ENRICHMENT"):
                journal.record(r)
        shadow = {**journal.update_outcomes(), **journal.summary()}
        gate=scanner.publication_gate(out.get("results",[]))
        if not gate["publish"]: raise SystemExit("publication gate: "+gate["reason"])
        md = report_mod.build(out, sectors, shadow, api.api_status())
        for name, obj in (("sectors.json", sectors), ("scan.json", out), ("shadow.json", shadow)):
            json.dump(obj, open(os.path.join(args.out, name), "w"), ensure_ascii=False, indent=2)
        open(os.path.join(args.out, "report.md"), "w", encoding="utf-8").write(md)
        print(md); return
    tickers = load_tickers(args)
    if args.cmd == "scan":
        out = scanner.scan(tickers, with_news=not args.no_news)
        shown = out["results"][:args.top]
        if args.record:
            for r in out["results"]:
                if r["verdict"] in ("BREAKOUT_CANDIDATE", "CHEAP_WATCH", "WATCH", "BLOCKED_QUALITY", "BLOCKED_KILL_SWITCH", "BLOCKED_GATES", "BLOCKED_ENRICHMENT"):
                    journal.record(r)
        print(json.dumps({"scanned": len(tickers), "errors": out["errors"],
                          "results": shown}, ensure_ascii=False, indent=2))
    elif args.cmd == "backtest":
        out = backtest.run(tickers, sectors=load_sectors(tickers))
        trades = out.pop("trades", [])
        print(json.dumps({**out, "sample_trades": trades[:10]}, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
