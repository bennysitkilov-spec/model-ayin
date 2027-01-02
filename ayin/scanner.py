import os
"""Model Ayin 1.1 scanner: separate Value / Breakout / News scores, P0-P3 gates.
No single weighted score. Verdict can be NOT_DECIDED. Official close only."""
from . import data, indicators as ind, api, api_sources
from .history_agent import history_agent
from .quality_gates import liquidity_gate
from .risk import kill_switch
from .sectors import load_sectors as _sector_map, normalize_sector

_SECTORS = None
def ticker_sector(ticker, fundamentals=None):
    """Canonical sector: data/sectors.json first, else normalised
    Yahoo fundamentals sector, else None (NA, never invented)."""
    global _SECTORS
    if _SECTORS is None: _SECTORS = _sector_map()
    return (_SECTORS.get(str(ticker).upper())
            or normalize_sector((fundamentals or {}).get('sector')))

SECTOR_ETFS = {"XLK": "Technology", "XLC": "Communication", "XLY": "ConsumerDisc",
               "XLP": "ConsumerStaples", "XLE": "Energy", "XLF": "Financials",
               "XLV": "Health", "XLI": "Industrials", "XLB": "Materials",
               "XLRE": "RealEstate", "XLU": "Utilities"}

def sector_strength(etfs=None):
 spy=ind.closes(data.fetch_bars("SPY"))
 out={}
 for etf,name in (etfs or SECTOR_ETFS).items():
  try:
   c=ind.closes(data.fetch_bars(etf))
   if len(c)<121 or len(spy)<121:
    out[etf]={"sector":name,"status":"NA_NO_SOURCE"}; continue
   rs={f"rs{n}":round((ind.ret(c,n)-ind.ret(spy,n))*100,2) for n in (20,60,120)}
   out[etf]={"sector":name,"status":"OK",**rs,
    "score":round(sum(rs.values())/3,2)}
  except Exception as e:
   out[etf]={"sector":name,"status":"ERROR","error":str(e)}
 return dict(sorted(out.items(),key=lambda kv:-(kv[1].get("score") or -999)))

def analyze(ticker, bars=None, fundamentals=None, news=None, cfg=None):
    cfg = cfg or {}
    min_price = cfg.get("min_price", 5); min_dvol = cfg.get("min_dollar_volume", 20e6)
    bars = bars if bars is not None else data.fetch_bars(ticker)
    r = {"ticker": ticker, "gates": {}, "scores": {}, "verdict": "NOT_DECIDED",
         "source": "yahoo-chart", "as_of": bars[-1]["date"] if bars else None}
    # P0 data integrity
    if len(bars) < 210:
        r["gates"]["P0"] = "BLOCK insufficient history"; return r
    c = ind.closes(bars); price = c[-1]
    dvol = ind.dollar_volume(bars)
    if price < min_price or (dvol or 0) < min_dvol:
        r["gates"]["P0"] = f"BLOCK liquidity price={price:.2f} dvol={dvol:,.0f}"; 
        r["price"] = round(price, 2); return r
    r["gates"]["P0"] = "OK"
    sma20, sma50, sma200 = ind.sma(c, 20), ind.sma(c, 50), ind.sma(c, 200)
    rsi, atr = ind.rsi(c), ind.atr(bars)
    ph, vr = ind.prior_high(bars, 20), ind.volume_ratio(bars)
    dd = ind.drawdown_52w(bars)
    # Breakout score 0-100 (hypothesis thresholds, to be falsified by backtest/shadow)
    bo, reasons = 0, []
    if ph and price > ph * 1.005: bo += 35; reasons.append(f"close>{ph:.2f} prior20high")
    if vr and vr >= 1.5: bo += 25; reasons.append(f"volume {vr:.2f}x")
    elif vr and vr >= 1.2: bo += 10; reasons.append(f"volume {vr:.2f}x weak")
    if price > sma20 > sma50: bo += 20; reasons.append("above SMA20>SMA50")
    if rsi and 55 <= rsi <= 75: bo += 20; reasons.append(f"RSI {rsi:.1f}")
    elif rsi and rsi > 75: reasons.append(f"RSI {rsi:.1f} extended")
    # Value score: forward PE when available; else labelled price-proxy only
    f = fundamentals if fundamentals is not None else data.fetch_fundamentals(ticker)
    val, vreasons = 0, []
    fpe = f.get("forward_pe")
    if fpe:
        val += 50 if fpe < 15 else 35 if fpe < 20 else 20 if fpe < 30 else 5
        vreasons.append(f"forwardPE {fpe:.1f}")
    else:
        vreasons.append("forwardPE NA_NO_SOURCE (proxy only)")
    if dd is not None:
        val += 25 if dd < -0.35 else 15 if dd < -0.20 else 5 if dd < -0.10 else 0
        vreasons.append(f"drawdown52w {dd*100:.1f}%")
    dev200 = price / sma200 - 1
    if -0.25 < dev200 < 0.05: val += 25; vreasons.append(f"vsSMA200 {dev200*100:.1f}%")
    # News score 0-3 + priced-in check
    n = news if news is not None else data.fetch_news(ticker)
    ret10 = ind.ret(c, 10) or 0
    priced_in = bool(n["score"] >= 2 and ret10 > 0.08)
    # Risk plan: R = max(2*ATR, 2% entry); reject risk > 8%; target 2R
    risk = max(2 * atr, 0.02 * price) if atr else None
    plan = None
    if risk and risk / price <= 0.08:
        plan = {"entry_ref": round(price, 2), "stop": round(price - risk, 2),
                "target_2r": round(price + 2 * risk, 2), "risk_pct": round(risk / price * 100, 2),
                "horizon_days": 20, "success": "+2R before -1R within 20 trading days"}
        r["gates"]["P3"] = "OK"
    else:
        r["gates"]["P3"] = "BLOCK risk>8% or no ATR"
    r["gates"]["P1"] = "OK" if fpe else "BLOCK value unverified (no forward PE)"
    r["gates"]["P2"] = "OK" if n["status"] == "OK" else "BLOCK news NA_NO_SOURCE"
    r.update(price=round(price, 2), sma20=round(sma20, 2), sma50=round(sma50, 2),
             sma200=round(sma200, 2), rsi=round(rsi, 1) if rsi else None,
             atr=round(atr, 2) if atr else None, volume_ratio=round(vr, 2) if vr else None,
             base_volume_ratio=round(ind.base_volume_ratio(bars), 2) if ind.base_volume_ratio(bars) else None,
             drawdown_52w_pct=round(dd * 100, 1) if dd is not None else None,
             dollar_volume=round(dvol), sector=ticker_sector(ticker, f), sector_etf=next((e for e,n in SECTOR_ETFS.items() if n==ticker_sector(ticker, f)), None), market_cap=f.get("market_cap"),
             forward_pe=fpe, plan=plan)
    r["scores"] = {"breakout": bo, "value": val, "news": n["score"]}; r["signal_at"] = bool(plan and bo >= 80 and len(bars) >= 210 and (plan["entry_ref"]-plan["stop"]) / price <= 0.08)
    r["reasons"] = {"breakout": reasons, "value": vreasons,
                    "news_items": [i["title"] for i in n["items"][:3]],
                    "news_priced_in": priced_in}
    # Verdict: AND gates, no compensation by average
    if bo >= 80 and plan and not priced_in:
        r["verdict"] = "BREAKOUT_CANDIDATE"
    elif val >= 60 and bo >= 40 and plan:
        r["verdict"] = "CHEAP_WATCH"
    elif bo >= 55 and plan:
        r["verdict"] = "WATCH"
    else:
        r["verdict"] = "NO_SIGNAL"
    if r["verdict"] in ("BREAKOUT_CANDIDATE", "CHEAP_WATCH", "WATCH") and any(str(r["gates"].get(g, "")).startswith("BLOCK") for g in ("P1", "P2")):
        r["verdict"] = "BLOCKED_GATES"
    quality = liquidity_gate(closes=[b["close"] for b in bars], volumes=[b["volume"] for b in bars], spread_pct=(f or {}).get("spread_pct"))
    try:
        hist = history_agent(bars)
    except Exception as e:
        hist = {"status": "NA_ERROR", "error": str(e)}
    dd = os.environ.get("AYIN_PORTFOLIO_DRAWDOWN_PCT")
    kill = kill_switch([r["price"], *(cfg.get("price_sources") or [])], portfolio_drawdown_pct=float(dd) if dd not in (None, "") else None)
    if os.environ.get("AYIN_KILL_SWITCH") == "1":
        kill = {**kill, "entries_allowed": False, "reasons": kill.get("reasons", []) + ["manual AYIN_KILL_SWITCH=1"]}
    blocking = [x for x in quality["reasons"] if not x.startswith("NA:")]
    quality["blocking_reasons"] = blocking  # NA spread is flagged, not silent
    if r["verdict"] in ("BREAKOUT_CANDIDATE", "BLOCKED_GATES") and blocking:
        r["verdict"] = "BLOCKED_QUALITY"
    if r["verdict"] in ("BREAKOUT_CANDIDATE", "CHEAP_WATCH", "WATCH", "BLOCKED_GATES") and not kill.get("entries_allowed", True):
        r["verdict"] = "BLOCKED_KILL_SWITCH"
    r.update(quality=quality, history=hist, kill_switch=kill)
    return r

SIGNAL_VERDICTS = ("BREAKOUT_CANDIDATE", "CHEAP_WATCH", "WATCH", "BLOCKED_GATES", "BLOCKED_ENRICHMENT", "BLOCKED_QUALITY", "BLOCKED_KILL_SWITCH")

def select_candidates(results, limit=30):
    """Select BEFORE enrichment: P0-passed signals only, with backfill;
    P0 failures / NO_SIGNAL never consume an enrichment slot."""
    eligible = [r for r in results if r.get("gates", {}).get("P0") == "OK" and r.get("verdict") in SIGNAL_VERDICTS]
    rank = {v: i for i, v in enumerate(SIGNAL_VERDICTS)}
    eligible.sort(key=lambda r: (rank[r["verdict"]], -r["scores"].get("breakout", 0), -r["scores"].get("value", 0)))
    return eligible[:limit] if limit else eligible

def scan(tickers, cfg=None, with_news=True, enrich_top=30):
    """Two-pass: fast price-only pass over universe, then enrich top candidates
    with news + fundamentals + SEC EDGAR + optional Finnhub. Avoids 626x slow calls."""
    results, errors = [], []
    empty_news = {"status": "SKIPPED", "items": [], "score": 0}
    for t in tickers:
        try:
            results.append(analyze(t, cfg=cfg, fundamentals={}, news=empty_news))
        except Exception as e:
            errors.append({"ticker": t, "error": type(e).__name__, "detail": str(e)[:120]})
    rank = {"BREAKOUT_CANDIDATE": 0, "CHEAP_WATCH": 1, "WATCH": 2, "BLOCKED_QUALITY": 3, "BLOCKED_KILL_SWITCH": 3, "BLOCKED_GATES": 3, "BLOCKED_ENRICHMENT": 3, "NO_SIGNAL": 4, "NOT_DECIDED": 5}
    def key(r):
        return (rank.get(r["verdict"], 9),
                -(r["scores"].get("breakout", 0) + r["scores"].get("value", 0)))
    results.sort(key=key); api_summary = {"status": "SKIPPED"}
    if with_news:
        by_ticker = {r["ticker"]: i for i, r in enumerate(results)}
        for r in select_candidates(results, enrich_top):
            i = by_ticker[r["ticker"]]
            try:
                enriched = analyze(r["ticker"], cfg=cfg)
                enriched["sec"] = api.sec_recent_filings(r["ticker"])
                enriched["finnhub"] = api.finnhub_quote(r["ticker"])
                _q = enriched["finnhub"].get("price",enriched["finnhub"].get("c")) if isinstance(enriched.get("finnhub"), dict) else None
                if enriched.get("verdict") in SIGNAL_VERDICTS:
                    enriched=apply_quality_gate(apply_kill_switch(enriched,enriched.get("finnhub")),enriched.get("quality"))
                    enriched["kill_switch_two_sources"]=enriched["kill_switch"]
                results[i] = enriched
            except Exception as e:
                blocked = dict(r); blocked["gates"] = dict(r.get("gates") or {}); blocked["verdict"] = "BLOCKED_ENRICHMENT"; blocked["gates"]["P1"] = "BLOCK enrichment failed"; blocked["gates"]["P2"] = "BLOCK enrichment failed"; blocked["enrichment"] = {"status": "NA_ERROR", "error": type(e).__name__}; results[i] = blocked
                errors.append({"ticker": r["ticker"], "error": "enrich:" + type(e).__name__})
        results.sort(key=key); api_summary = {"status": "SKIPPED"}
    # All 8 API sources (source+available_ts per record, NA_* on gaps,
      
        # a failed source is an explicit NA record, not a scan failure.
        try:
            api_summary = api_sources.enrich_candidates(select_candidates(results, enrich_top))
        except Exception as e:
            errors.append({"ticker": "API_SOURCES", "error": type(e).__name__})
            for _r in select_candidates(results, enrich_top):
                if _r.get("verdict") in ("BREAKOUT_CANDIDATE", "CHEAP_WATCH", "WATCH"):
                    _r["verdict"] = "BLOCKED_ENRICHMENT"; _r.setdefault("gates", {})["P1"] = "BLOCK api enrichment failed"; _r["gates"]["P2"] = "BLOCK api enrichment failed"
            api_summary = {**api_sources.summarize(results), "status": "NA_ERROR", "error": type(e).__name__}
    try:
        macro = api_sources.fred_macro() if results else None
    except Exception as e:  # network failure must not kill scan
        macro = {"status": "NA_NETWORK", "error": type(e).__name__}
        errors.append({"ticker": "FRED_MACRO", "error": type(e).__name__})
    return {"results": results, "errors": errors, "api_sources": api_summary, "macro_fred": macro}

def apply_quality_gate(result,quality):
 result=dict(result); q=dict(quality or {})
 blocking=q.get("blocking_reasons")
 if blocking is None:
  blocking=[] if q.get("passed",True) else q.get("reasons",["quality"])
 q["blocking_reasons"]=blocking; q["verdict_before"]=result.get("verdict")
 result["quality_gate"]=q; result["quality"]=q
 if blocking: result["verdict"]="BLOCKED_QUALITY"
 return result

def market_closed_now(now=None):
 from datetime import datetime
 from zoneinfo import ZoneInfo
 now=now or datetime.now(ZoneInfo("America/New_York"))
 if now.weekday()>=5: return True
 mins=now.hour*60+now.minute
 return not (9*60+30 <= mins < 16*60)

def apply_kill_switch(result,quote,market_closed=None,has_key=None):
 result=dict(result)
 if has_key is None: has_key=bool(os.environ.get("FINNHUB_API_KEY"))
 if market_closed is None: market_closed=market_closed_now()
 yahoo=result.get("price")
 fin=(quote or {}).get("price") or (quote or {}).get("c") if isinstance(quote,dict) else quote
 status="OK"; reasons=[]
 if not has_key: status="NA_NO_KEY"; reasons=["NA_NO_KEY: FINNHUB_API_KEY missing"]
 elif not market_closed: status="NA_MARKET_OPEN"; reasons=["NA_MARKET_OPEN: Finnhub/Yahoo not comparable"]
 elif not fin or not yahoo: status="NA_NO_SOURCE"; reasons=["NA_NO_SOURCE: explicit two sources required"]
 else:
  gap=100*(max(fin,yahoo)/min(fin,yahoo)-1)
  if gap>2.0: status="BLOCKED"; reasons=[f"price source gap {gap:.2f}% > limit"]
 result["kill_switch"]={"status":status,"entries_allowed":status=="OK",
  "reasons":reasons,"sources":{"yahoo":yahoo,"finnhub":fin},
  "market_closed":bool(market_closed),"verdict_before":result.get("verdict")}
 if status!="OK": result["verdict"]="BLOCKED_KILL_SWITCH"
 return result

def publication_gate(results):
 statuses=[((r.get('kill_switch') or {}).get('status') if isinstance(r.get('kill_switch'),dict) else r.get('kill_switch')) for r in results]
 ok=statuses.count('OK')
 if not any(statuses):
  return {'publish':True,'ok':0,'total':len(statuses),'reason':'NO_CANDIDATES'}
 if any(s=='BLOCKED' for s in statuses):
     return {'publish':False,'ok':ok,'total':len(statuses),'reason':'BLOCKED'}
 if ok:
     return {'publish':True,'ok':ok,'total':len(statuses),'reason':'OK'}
 present=[s for s in statuses if s]

 if present and all(s in ('NA_NO_SOURCE','NA_NO_KEY') for s in present):

     return {'publish':False,'ok':0,'total':len(statuses),'reason':'ALL_NA_NO_SOURCE_OR_KEY'}

 return {'publish':True,'ok':0,'total':len(statuses),'reason':'NA_NOT_ALL_NO_SOURCE_OR_KEY'}
