"""Per-ticker professional dossier: 20+ sources, deep technicals, bear case,
risk, evidence table. Separate scores, AND gates, NOT_DECIDED allowed.
Same underlying datum from two aggregators is NOT counted as two evidences."""
from datetime import datetime, timezone
from . import data, indicators as ind, scanner, sources, technicals, risk, api

MARKET_TICKERS = {"SPY": "S&P500", "QQQ": "Nasdaq100", "IWM": "Russell2000",
                  "^VIX": "VIX", "^TNX": "US10Y_yield_x10", "DX-Y.NYB": "DXY",
                  "CL=F": "WTI_oil", "GC=F": "Gold", "BTC-USD": "Bitcoin"}

def market_context():
    from concurrent.futures import ThreadPoolExecutor
    def one(item):
        t, name = item
        try:
            bars = data.fetch_bars(t); c = ind.closes(bars)
            return t, {"name": name, "status": "OK" if c else "NA_NO_SOURCE",
                      "last": round(c[-1], 2) if c else None,
                      "as_of": bars[-1]["date"] if bars else None,
                      "ret20_pct": round(100 * ind.ret(c, 20), 2) if ind.ret(c, 20) is not None else None,
                      "above_sma200": bool(ind.sma(c, 200) and c[-1] > ind.sma(c, 200))}
        except Exception as e:
            return t, {"name": name, "status": "NA_NO_SOURCE", "error": type(e).__name__}
    with ThreadPoolExecutor(max_workers=9) as ex:
        return dict(ex.map(one, MARKET_TICKERS.items()))
    out = {}
    for t, name in MARKET_TICKERS.items():
        try:
            bars = data.fetch_bars(t)
            c = ind.closes(bars)
            out[t] = {"name": name, "status": "OK" if c else "NA_NO_SOURCE",
                      "last": round(c[-1], 2) if c else None,
                      "as_of": bars[-1]["date"] if bars else None,
                      "ret20_pct": round(100 * ind.ret(c, 20), 2) if ind.ret(c, 20) is not None else None,
                      "above_sma200": bool(ind.sma(c, 200) and c[-1] > ind.sma(c, 200))}
        except Exception as e:
            out[t] = {"name": name, "status": "NA_NO_SOURCE", "error": type(e).__name__}
    return out

def bear_case(r, deep, src):
    """Strongest opposing argument from the same evidence; thesis-failure sign."""
    pts = []
    price, sma200 = r.get("price"), r.get("sma200")
    if price and sma200 and price < sma200:
        pts.append(f"below SMA200 ({price} < {sma200}): long trend not repaired")
    if (r.get("rsi") or 0) > 75:
        pts.append(f"RSI {r['rsi']} extended: chasing risk")
    if r.get("forward_pe") and r["forward_pe"] > 30:
        pts.append(f"forward PE {r['forward_pe']:.1f}: priced for growth, little margin of safety")
    if not r.get("forward_pe"):
        pts.append("valuation unverified (forward PE NA): cheapness is a proxy, not proof")
    si = src.get("finra_short_interest") or {}
    if si.get("days_to_cover") and si["days_to_cover"] >= 4:
        pts.append(f"short cover {si['days_to_cover']}d: crowded short = risk and possible fuel, both ways")
    st = src.get("stocktwits") or {}
    if st.get("bullish") and st.get("bearish") is not None and st["bullish"] >= 8 and st["bearish"] == 0:
        pts.append("retail sentiment one-sided bullish: crowding alert")
    if (r.get("drawdown_52w_pct") or 0) < -40:
        pts.append(f"drawdown {r['drawdown_52w_pct']}% from 52w high: falling-knife/value-trap risk until base+close confirm")
    plan = r.get("plan") or {}
    return {"points": pts or ["no strong bear point from available evidence; absence is not proof"],
            "thesis_failure": f"official close below stop {plan.get('stop')}" if plan else "no valid risk plan",
            "first_sign": "close back below breakout level on rising volume, or guidance/filing deterioration in SEC/news"}

def build(ticker, portfolio_value=None, holdings=None, with_macro=True):
    ticker = ticker.upper()
    bars = data.fetch_bars(ticker)
    r = scanner.analyze(ticker, bars=bars)
    deep = technicals.deep(bars) if len(bars) >= 60 else {"status": "NA_NO_SOURCE"}
    cik = None
    try:
        cik = api.sec_cik(ticker)
    except Exception:
        cik = None
    src = {}
    src["yahoo_chart"] = {"source": "yahoo_chart", "status": "OK" if bars else "NA_NO_SOURCE",
                          "as_of": bars[-1]["date"] if bars else None,
                          "link": f"https://finance.yahoo.com/quote/{ticker}",
                          "fetched_at": sources.now()}
    src["yahoo_fundamentals"] = {"source": "yahoo_fundamentals",
        "status": "OK" if r.get("forward_pe") or r.get("market_cap") else "NA_NO_SOURCE",
        "forward_pe": r.get("forward_pe"), "market_cap": r.get("market_cap"),
        "sector": r.get("sector"), "link": f"https://finance.yahoo.com/quote/{ticker}",
        "fetched_at": sources.now()}
    src["yahoo_rss"] = {"source": "yahoo_rss",
        "status": "OK" if (r.get("reasons") or {}).get("news_items") else "NA_NO_SOURCE",
        "items": (r.get("reasons") or {}).get("news_items", []),
        "link": f"https://finance.yahoo.com/quote/{ticker}/news", "fetched_at": sources.now()}
    # parallel fetch: 20+ sources must not serialize into minutes of timeouts
    from concurrent.futures import ThreadPoolExecutor
    jobs = {
        "stooq_daily": lambda: sources.stooq_last(ticker),
        "nasdaq_quote": lambda: sources.nasdaq_quote(ticker),
        "sec_edgar": lambda: api.sec_recent_filings(ticker),
        "sec_xbrl": lambda: sources.sec_xbrl(ticker, cik),
        "sec_insider": lambda: sources.sec_insider(ticker, cik),
        "finra_short_interest": lambda: sources.finra_short_interest(ticker),
        "finra_short_volume": lambda: sources.finra_short_volume(ticker),
        "iborrowdesk": lambda: sources.iborrowdesk(ticker),
        "yahoo_options": lambda: sources.yahoo_options(ticker),
        "google_news_rss": lambda: sources.google_news(ticker),
        "stocktwits": lambda: sources.stocktwits(ticker),
        "reddit_search": lambda: sources.reddit_search(ticker),
        "finnhub": lambda: api.finnhub_quote(ticker),
        "alpha_vantage": lambda: sources.alpha_vantage(ticker),
        "fmp": lambda: sources.fmp(ticker),
    }
    if with_macro:
        jobs.update({
            "cboe_vix": sources.cboe_vix,
            "fred_dgs10": lambda: sources.fred_series("DGS10"),
            "fred_dgs2": lambda: sources.fred_series("DGS2"),
            "fred_unrate": lambda: sources.fred_series("UNRATE", 400),
            "treasury_fiscal": sources.treasury_rates,
            "bls_cpi": sources.bls_cpi,
        })
    with ThreadPoolExecutor(max_workers=12) as ex:
        futs = {k: ex.submit(fn) for k, fn in jobs.items()}
        for k, fut in futs.items():
            try:
                src[k] = fut.result(timeout=45)
            except Exception as e:
                src[k] = {"source": k, "status": "NA_NO_SOURCE",
                          "error": type(e).__name__, "fetched_at": sources.now(), "link": ""}
    src.update(sources.link_only(ticker))
    market = market_context()
    # price cross-check + kill switch (same datum twice != two evidences)
    prices = [r.get("price"),
              (src["stooq_daily"] or {}).get("close"),
              (src["nasdaq_quote"] or {}).get("price"),
              (src["finnhub"] or {}).get("price")]
    ks = risk.kill_switch(prices)
    # beta/correlation vs SPY and QQQ
    betas = {}
    for bench in ("SPY", "QQQ"):
        try:
            betas[bench] = risk.beta_correlation(bars, data.fetch_bars(bench))
        except Exception as e:
            betas[bench] = {"status": "NA_NO_SOURCE", "error": type(e).__name__}
    plan = r.get("plan") or {}
    sizing = (risk.position_size(portfolio_value, plan.get("entry_ref"), plan.get("stop"))
              if portfolio_value and plan else
              {"status": "NA_NO_SOURCE",
               "note": "pass --portfolio-value for sizing example; quantity unverified until broker check"})
    verdict = r["verdict"]
    if not ks["entries_allowed"] and verdict == "BREAKOUT_CANDIDATE":
        verdict = "NOT_DECIDED (kill switch: " + "; ".join(ks["reasons"]) + ")"
    return {
        "ticker": ticker, "generated_at": datetime.now(timezone.utc).isoformat(),
        "as_of_close": r.get("as_of"), "verdict": verdict,
        "scores_separate_no_average": r.get("scores"), "gates_P0_P3": r.get("gates"),
        "price": r.get("price"), "plan_written_exit": plan,
        "confirmation": "official close only; intraday touch does not confirm/invalidate",
        "technicals_deep": deep,
        "bear": bear_case(r, deep, src),
        "risk": {"beta_correlation": betas, "sizing_example": sizing, "kill_switch": ks,
                 "portfolio_exposure": risk.portfolio_exposure(holdings) if holdings else
                     {"status": "NA_NO_SOURCE", "note": "no owner-supplied holdings file"}},
        "market_context": market,
        "sources": src,
        "coverage": sources.coverage(src),
        "evidence_rule": "every source above has status+link+fetched_at; gaps are explicit, never silently omitted; duplicate aggregators are not independent evidence",
        "disclaimer": "candidate/research only, not investment advice, no trade executed",
    }

def to_markdown(d):
    cov = d["coverage"]
    lines = [f"# מודל ע — תיק מניה {d['ticker']} ({d['generated_at']})", "",
             f"**פסק: {d['verdict']}** | מחיר ${d.get('price')} | סגירה {d.get('as_of_close')}",
             f"ציונים נפרדים (בלי ממוצע): {d['scores_separate_no_average']} | שערים: {d['gates_P0_P3']}",
             f"תוכנית יציאה כתובה: {d['plan_written_exit']}", "",
             "## דובי", *[f"- {p}" for p in d["bear"]["points"]],
             f"- כשל תזה: {d['bear']['thesis_failure']}", "",
             "## טכני עמוק", f"- מבנה: {(d['technicals_deep'].get('structure') or {}).get('label')}",
             f"- תבניות: {[p.get('pattern') for p in d['technicals_deep'].get('patterns', [])]}",
             f"- MACD: {d['technicals_deep'].get('macd')} | נר: {(d['technicals_deep'].get('candle') or {}).get('label')}",
             f"- תמיכה/התנגדות: {d['technicals_deep'].get('support_resistance')}", "",
             f"## מקורות ({cov['ok']}/{cov['sources_checked']} OK)", ""]
    for sid, s in d["sources"].items():
        if isinstance(s, dict):
            lines.append(f"- {sid}: {s.get('status')} | {s.get('link','')} | {s.get('fetched_at','')}"
                         + (f" | {s['note']}" if s.get("note") else ""))
    lines += ["", f"חוסרים גלויים: {cov['gaps']}", "", d["disclaimer"]]
    return "\n".join(lines)
