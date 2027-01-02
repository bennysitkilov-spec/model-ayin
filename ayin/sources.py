"""Professional multi-source layer for Model Ayin (investment-house grade).

24 registered sources. Every result carries: source, status, fetched_at, link.
Status vocabulary (never invented data):
  OK            data retrieved and parsed
  NA_NO_SOURCE  endpoint blocked / empty / parse failed (error type kept)
  NA_NO_KEY     optional account API, key not configured in env/GitHub Secrets
  LINK_ONLY     no legitimate free programmatic API; human link provided only
  MANUAL        paid/manual check (e.g. borrow); link provided only

Permissions model: this code can only use (a) public no-key endpoints and
(b) API keys the owner explicitly stores in GitHub Secrets / local env.
It cannot inherit Muse's connected accounts, browser sessions or user
permissions, and it never asks for broker/bank passwords. Keys are read
from environment variables only and are never written to disk or reports.
"""
import csv, gzip, io, json, os, re, urllib.request, urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

UA = {"User-Agent": "Mozilla/5.0 (ModelAyin/2.0 research)"}
SEC_UA = {"User-Agent": os.environ.get("SEC_USER_AGENT") or ( "ModelAyin research contact@example.com"),
          "Accept-Encoding": "gzip"}

def now():
    return datetime.now(timezone.utc).isoformat()

def base(source, link, status="NA_NO_SOURCE"):
    return {"source": source, "status": status, "link": link, "fetched_at": now()}

def _get(url, headers=None, timeout=10):
    req = urllib.request.Request(url, headers={**UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
        if r.headers.get("Content-Encoding") == "gzip":
            raw = gzip.decompress(raw)
        return raw

def _json(url, headers=None, timeout=10):
    return json.loads(_get(url, headers, timeout))

def _key(name):
    return os.environ.get(name, "").strip()

# ---------------------------------------------------------------- registry
# id, name, category, access, env key (if any), what it proves
REGISTRY = [
 ("yahoo_chart",      "Yahoo Finance chart",        "price",      "no_key", None),
 ("stooq_daily",      "Stooq daily CSV",            "price_xcheck","no_key", None),
 ("nasdaq_quote",     "Nasdaq API quote",           "price_xcheck","no_key", None),
 ("yahoo_fundamentals","Yahoo quoteSummary",        "fundamental","no_key", None),
 ("sec_edgar",        "SEC EDGAR submissions",      "filings",    "no_key", None),
 ("sec_xbrl",         "SEC XBRL companyconcept",    "fundamental","no_key", None),
 ("sec_insider",      "SEC Form 4 (insiders)",      "insider",    "no_key", None),
 ("finra_short_interest","FINRA short interest",    "short",      "no_key", None),
 ("finra_short_volume","FINRA daily short volume",  "short",      "no_key", None),
 ("iborrowdesk",      "iBorrowDesk borrow",         "borrow",     "manual", None),
 ("yahoo_options",    "Yahoo options chain",        "options",    "no_key", None),
 ("cboe_vix",         "CBOE VIX history",           "macro_vol",  "no_key", None),
 ("fred_macro",       "FRED macro CSV (DGS10 etc.)","macro",      "no_key", None),
 ("treasury_fiscal",  "US Treasury FiscalData",     "macro",      "no_key", None),
 ("bls_cpi",          "BLS public API (CPI)",       "macro",      "no_key", None),
 ("yahoo_rss",        "Yahoo Finance RSS",          "news",       "no_key", None),
 ("google_news_rss",  "Google News RSS",            "news",       "no_key", None),
 ("stocktwits",       "StockTwits stream API",      "sentiment",  "no_key", None),
 ("reddit_search",    "Reddit search JSON",         "sentiment",  "no_key", None),
 ("tradingview",      "TradingView technicals",     "technical_xcheck","link_only", None),
 ("x_search",         "X (Twitter) search",         "sentiment",  "link_only", None),
 ("finnhub",          "Finnhub quote/news",         "account_api","key", "FINNHUB_API_KEY"),
 ("alpha_vantage",    "Alpha Vantage overview",     "account_api","key", "ALPHAVANTAGE_API_KEY"),
 ("fmp",              "Financial Modeling Prep",    "account_api","key", "FMP_API_KEY"),
]

def registry():
    out = []
    for sid, name, cat, access, env in REGISTRY:
        out.append({"id": sid, "name": name, "category": cat, "access": access,
                    "env_key": env,
                    "configured": (bool(_key(env)) if env else access == "no_key")})
    return out

# ---------------------------------------------------------------- price xcheck
def stooq_last(ticker):
    url = f"https://stooq.com/q/d/l/?s={ticker.lower()}.us&i=d"
    out = base("stooq_daily", url)
    try:
        rows = list(csv.DictReader(io.StringIO(_get(url).decode("utf-8", "replace"))))
        rows = [r for r in rows if r.get("Close") not in (None, "", "N/D")]
        if not rows:
            out["error"] = "empty"; return out
        last = rows[-1]
        out.update(status="OK", date=last["Date"], close=float(last["Close"]),
                   volume=float(last.get("Volume") or 0))
    except Exception as e:
        out["error"] = type(e).__name__
    return out

def nasdaq_quote(ticker):
    url = f"https://api.nasdaq.com/api/quote/{ticker}/info?assetClass=stocks"
    out = base("nasdaq_quote", f"https://www.nasdaq.com/market-activity/stocks/{ticker.lower()}")
    try:
        d = _json(url, {"Accept": "application/json", "Origin": "https://www.nasdaq.com",
                        "Referer": "https://www.nasdaq.com/"})
        p = (((d.get("data") or {}).get("primaryData") or {}).get("lastSalePrice") or "")
        price = float(re.sub(r"[^0-9.]", "", str(p))) if p else None
        if not price:
            out["error"] = "empty"; return out
        out.update(status="OK", price=price)
    except Exception as e:
        out["error"] = type(e).__name__
    return out

# ---------------------------------------------------------------- SEC XBRL
def sec_xbrl(ticker, cik):
    """Official reported revenue / net income / assets from XBRL (no key)."""
    out = base("sec_xbrl", "https://www.sec.gov/edgar/search/")
    if not cik:
        out["error"] = "no_cik"; return out
    concepts = {"revenue": ["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues"],
                "net_income": ["NetIncomeLoss"], "assets": ["Assets"],
                "shares_out": ["EntityCommonStockSharesOutstanding"]}
    got = {}
    for field, names in concepts.items():
        for name in names:
            try:
                d = _json(f"https://data.sec.gov/api/xbrl/companyconcept/CIK{cik:010d}/us-gaap/{name}.json",
                          SEC_UA)
                units = d.get("units") or {}
                series = units.get("USD") or units.get("shares") or []
                annual = [x for x in series if x.get("form") in ("10-K", "20-F") and x.get("val") is not None]
                pick = (annual or series)[-1] if (annual or series) else None
                if pick:
                    got[field] = {"value": pick["val"], "end": pick.get("end"),
                                  "form": pick.get("form"), "concept": name}
                    break
            except Exception:
                continue
    if got:
        out.update(status="OK", cik=cik, **got)
    else:
        out["error"] = "no_xbrl_series"
    return out

def sec_insider(ticker, cik, limit=10):
    """Form 4 filing dates/links from EDGAR submissions. Direction/size are
    NOT extracted here; labelled as such (never guessed)."""
    out = base("sec_insider", "https://www.sec.gov/edgar/search/")
    if not cik:
        out["error"] = "no_cik"; return out
    try:
        d = _json(f"https://data.sec.gov/submissions/CIK{cik:010d}.json", SEC_UA)
        rec = d["filings"]["recent"]; items = []
        for form, date, acc, doc in zip(rec["form"], rec["filingDate"],
                                        rec["accessionNumber"], rec["primaryDocument"]):
            if form != "4":
                continue
            items.append({"date": date,
                          "link": f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-','')}/{doc}"})
            if len(items) >= limit:
                break
        out.update(status="OK", form4_count_recent=len(items), items=items,
                   note="direction/size not extracted; open filing to verify buy vs sell")
    except Exception as e:
        out["error"] = type(e).__name__
    return out

# ---------------------------------------------------------------- FINRA short
def _finra_dates(days_back=20):
    d = datetime.now(timezone.utc).date()
    for i in range(days_back):
        yield d - timedelta(days=i)

def finra_short_interest(ticker):
    """Biweekly short interest file; settlement lag ~10d, labelled."""
    out = base("finra_short_interest", "https://www.finra.org/finra-data/browse-catalog/equity-short-interest")
    # settlement dates only: ~15th and month-end (business day adjusted back)
    from datetime import date as _date
    today = datetime.now(timezone.utc).date(); cands = []
    for i in range(4):
        mm, yy = today.month - i, today.year
        while mm <= 0: mm += 12; yy -= 1
        last = _date(yy + (mm == 12), mm % 12 + 1, 1) - timedelta(days=1)
        for cand in (last, _date(yy, mm, 15)):
            while cand.weekday() >= 5: cand -= timedelta(days=1)
            if cand <= today: cands.append(cand)
    for d in sorted(set(cands), reverse=True):
        url = f"https://cdn.finra.org/equity/otcmarket/biweekly/shrt{d.strftime('%Y%m%d')}.csv"
        cache = os.path.join(os.path.dirname(__file__), "..", "data", "cache",
                             f"finra_shrt{d.strftime('%Y%m%d')}.csv")
        try:
            if os.path.exists(cache):
                text = open(cache, encoding="utf-8", errors="replace").read()
            else:
                text = _get(url, timeout=20).decode("utf-8", "replace")
                os.makedirs(os.path.dirname(cache), exist_ok=True)
                open(cache, "w", encoding="utf-8").write(text)
        except Exception:
            continue
        for row in csv.DictReader(io.StringIO(text), delimiter="|"):
            sym = (row.get("symbolCode") or row.get("Symbol") or "").strip().upper()
            if sym == ticker.upper():
                def num(*keys):
                    for k in keys:
                        v = row.get(k)
                        if v not in (None, ""):
                            try: return float(str(v).replace(",", ""))
                            except ValueError: pass
                    return None
                out.update(status="OK", settlement_date=d.isoformat(),
                           short_interest=num("currentShortPositionQuantity", "ShortInterest"),
                           prev_short_interest=num("previousShortPositionQuantity"),
                           avg_daily_volume=num("averageDailyVolumeQuantity"),
                           days_to_cover=num("daysToCoverQuantity"),
                           lag_note="biweekly settlement, ~10d lag; not live positioning")
                return out
        out["error"] = "ticker_not_in_latest_file"; return out
    out["error"] = "no_file_found"
    return out

def finra_short_volume(ticker):
    """Daily Reg SHO short volume. Volume is NOT positions; labelled."""
    out = base("finra_short_volume", "https://www.finra.org/finra-data/browse-catalog/reg-sho-daily-short-sale-volume")
    for d in _finra_dates(8):
        url = f"https://cdn.finra.org/equity/regsho/daily/CNMSshvol{d.strftime('%Y%m%d')}.txt"
        try:
            text = _get(url, timeout=12).decode("utf-8", "replace")
        except Exception:
            continue
        for line in text.splitlines()[1:]:
            parts = line.split("|")
            if len(parts) >= 5 and parts[1].strip().upper() == ticker.upper():
                short_v, total_v = float(parts[2]), float(parts[4])
                out.update(status="OK", date=d.isoformat(), short_volume=short_v,
                           total_volume=total_v,
                           short_volume_pct=round(100 * short_v / total_v, 1) if total_v else None,
                           note="daily short VOLUME, not short positions")
                return out
        out["error"] = "ticker_not_in_latest_file"; return out
    out["error"] = "no_file_found"
    return out

def iborrowdesk(ticker):
    return {**base("iborrowdesk", f"https://www.iborrowdesk.com/report/{ticker}", "MANUAL"),
            "note": "borrow fee/availability: automatic API is paid; free manual check at link"}

# ---------------------------------------------------------------- options
def yahoo_options(ticker):
    """Yahoo option chain (crumb flow). IV/Put-Call/MaxPain are calculations."""
    import http.cookiejar
    out = base("yahoo_options", f"https://finance.yahoo.com/quote/{ticker}/options")
    try:
        cj = http.cookiejar.CookieJar()
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
        def get(url):
            req = urllib.request.Request(url, headers=UA)
            with opener.open(req, timeout=15) as r:
                return r.read()
        try: get("https://fc.yahoo.com")
        except Exception: pass
        crumb = get("https://query1.finance.yahoo.com/v1/test/getcrumb").decode().strip()
        d = json.loads(get(f"https://query1.finance.yahoo.com/v7/finance/options/"
                           f"{urllib.parse.quote(ticker)}?crumb={urllib.parse.quote(crumb)}"))
        res = ((d.get("optionChain") or {}).get("result") or [None])[0]
        if not res or not res.get("options"):
            out["error"] = "empty_chain"; return out
        chain = res["options"][0]
        calls, puts = chain.get("calls") or [], chain.get("puts") or []
        def tot(opts, k): return sum(o.get(k) or 0 for o in opts)
        cv, pv, coi, poi = tot(calls, "volume"), tot(puts, "volume"), tot(calls, "openInterest"), tot(puts, "openInterest")
        spot = (res.get("quote") or {}).get("regularMarketPrice")
        ivs = [o["impliedVolatility"] for o in calls + puts
               if o.get("impliedVolatility") and spot and abs((o.get("strike") or 0) / spot - 1) < 0.05]
        strikes = sorted({o["strike"] for o in calls + puts if o.get("strike")})
        def pain(k):
            return (sum(max(0, k - o["strike"]) * (o.get("openInterest") or 0) for o in calls) +
                    sum(max(0, o["strike"] - k) * (o.get("openInterest") or 0) for o in puts))
        expiry = chain.get("expirationDate")
        out.update(status="OK", spot=spot,
                   expiry=datetime.fromtimestamp(expiry, timezone.utc).strftime("%Y-%m-%d") if expiry else None,
                   put_call_volume=round(pv / cv, 2) if cv else None,
                   put_call_oi=round(poi / coi, 2) if coi else None,
                   atm_iv_pct=round(100 * sorted(ivs)[len(ivs) // 2], 1) if ivs else None,
                   max_pain=min(strikes, key=pain) if strikes else None,
                   note="delayed chain; IV/Put-Call/MaxPain are labelled calculations, no flow/Greeks")
    except Exception as e:
        out["error"] = type(e).__name__
    return out

# ---------------------------------------------------------------- macro
def cboe_vix():
    url = "https://cdn.cboe.com/api/global/delayed_quotes/charts/historical/_VIX.json"
    out = base("cboe_vix", "https://www.cboe.com/tradable_products/vix/")
    try:
        d = _json(url)
        data = d.get("data") or []
        if not data:
            out["error"] = "empty"; return out
        last = data[-1]
        out.update(status="OK", date=last.get("date"), vix=last.get("close"))
    except Exception as e:
        out["error"] = type(e).__name__
    return out

def fred_series(series="DGS10", days=45):
    start = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%d")
    url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series}&cosd={start}"
    out = base("fred_macro", f"https://fred.stlouisfed.org/series/{series}")
    try:
        rows = [r for r in csv.DictReader(io.StringIO(_get(url).decode("utf-8", "replace")))
                if r.get(series) not in (None, "", ".")]
        if not rows:
            out["error"] = "empty"; return out
        out.update(status="OK", series=series, date=rows[-1].get("observation_date") or rows[-1].get("DATE"),
                   value=float(rows[-1][series]))
    except Exception as e:
        out["error"] = type(e).__name__
    return out

def treasury_rates():
    url = ("https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v2/accounting/"
           "od/avg_interest_rates?page[size]=5&sort=-record_date")
    out = base("treasury_fiscal", "https://fiscaldata.treasury.gov/")
    try:
        d = _json(url)
        rows = d.get("data") or []
        if not rows:
            out["error"] = "empty"; return out
        out.update(status="OK", record_date=rows[0].get("record_date"),
                   sample=[{"security": r.get("security_desc"), "avg_rate": r.get("avg_interest_rate_amt")}
                           for r in rows[:3]])
    except Exception as e:
        out["error"] = type(e).__name__
    return out

def bls_cpi():
    url = "https://api.bls.gov/publicAPI/v2/timeseries/data/CUSR0000SA0?latest=true"
    out = base("bls_cpi", "https://www.bls.gov/cpi/")
    try:
        d = _json(url)
        series = ((d.get("Results") or {}).get("series") or [{}])[0]
        data = series.get("data") or []
        if not data:
            out["error"] = "empty"; return out
        out.update(status="OK", year=data[0].get("year"), period=data[0].get("periodName"),
                   cpi_index=data[0].get("value"))
    except Exception as e:
        out["error"] = type(e).__name__
    return out

def macro_pack():
    return {"cboe_vix": cboe_vix(), "fred_dgs10": fred_series("DGS10"),
            "fred_dgs2": fred_series("DGS2"), "fred_unrate": fred_series("UNRATE", 400),
            "treasury_fiscal": treasury_rates(), "bls_cpi": bls_cpi()}

# ---------------------------------------------------------------- news/sentiment
def google_news(ticker, limit=8):
    url = ("https://news.google.com/rss/search?q=" +
           urllib.parse.quote(f"{ticker} stock") + "&hl=en-US&gl=US&ceid=US:en")
    out = base("google_news_rss", url)
    try:
        root = ET.fromstring(_get(url))
        items = [{"title": (it.findtext("title") or "").strip(),
                  "link": it.findtext("link") or "",
                  "published": it.findtext("pubDate") or ""}
                 for it in root.iter("item")][:limit]
        out.update(status="OK" if items else "NA_NO_SOURCE", items=items)
    except Exception as e:
        out["error"] = type(e).__name__
    return out

def stocktwits(ticker, limit=15):
    url = f"https://api.stocktwits.com/api/2/streams/symbol/{ticker}.json"
    out = base("stocktwits", f"https://stocktwits.com/symbol/{ticker}")
    try:
        d = _json(url)
        msgs = d.get("messages") or []
        bull = bear = 0
        for m in msgs:
            s = (((m.get("entities") or {}).get("sentiment") or {}).get("basic"))
            bull += s == "Bullish"; bear += s == "Bearish"
        out.update(status="OK" if msgs else "NA_NO_SOURCE", messages=len(msgs),
                   bullish=bull, bearish=bear,
                   note="self-tagged retail sentiment; crowding alert only, never an entry trigger")
    except Exception as e:
        out["error"] = type(e).__name__
    return out

def reddit_search(ticker, limit=8):
    url = ("https://www.reddit.com/search.json?q=" + urllib.parse.quote(f"${ticker} OR {ticker} stock") +
           f"&sort=new&limit={limit}")
    out = base("reddit_search", f"https://www.reddit.com/search/?q={ticker}&sort=new")
    try:
        d = _json(url)
        children = ((d.get("data") or {}).get("children")) or []
        items = [{"title": c["data"].get("title"), "subreddit": c["data"].get("subreddit"),
                  "score": c["data"].get("score")} for c in children if c.get("data")]
        out.update(status="OK" if items else "NA_NO_SOURCE", items=items,
                   note="noisy retail sample; crowding alert only")
    except Exception as e:
        out["error"] = type(e).__name__
    return out

def link_only(ticker):
    return {
      "tradingview": {**base("tradingview",
          f"https://www.tradingview.com/symbols/{ticker}/technicals/", "LINK_ONLY"),
          "note": "no legitimate free public API; human/browser check, rating alone is not full technicals"},
      "x_search": {**base("x_search",
          f"https://x.com/search?q=%24{ticker}&src=typed_query&f=live", "LINK_ONLY"),
          "note": "X API is paid; browser/human check only, sentiment never triggers entry"},
    }

# ---------------------------------------------------------------- account APIs (keys via Secrets only)
def alpha_vantage(ticker):
    key = _key("ALPHAVANTAGE_API_KEY")
    out = base("alpha_vantage", "https://www.alphavantage.co/", "NA_NO_KEY" if not key else "NA_NO_SOURCE")
    if not key:
        out["note"] = "set ALPHAVANTAGE_API_KEY in GitHub Secrets to enable"; return out
    try:
        d = _json("https://www.alphavantage.co/query?function=OVERVIEW&symbol=" +
                  urllib.parse.quote(ticker) + "&apikey=" + urllib.parse.quote(key))
        if not d.get("Symbol"):
            out["error"] = "empty_or_rate_limited"; return out
        out.update(status="OK", sector=d.get("Sector"), pe=d.get("PERatio"),
                   forward_pe=d.get("ForwardPE"), analyst_target=d.get("AnalystTargetPrice"),
                   market_cap=d.get("MarketCapitalization"))
    except Exception as e:
        out["error"] = type(e).__name__
    return out

def fmp(ticker):
    key = _key("FMP_API_KEY")
    out = base("fmp", "https://site.financialmodelingprep.com/", "NA_NO_KEY" if not key else "NA_NO_SOURCE")
    if not key:
        out["note"] = "set FMP_API_KEY in GitHub Secrets to enable"; return out
    try:
        d = _json("https://financialmodelingprep.com/api/v3/quote/" +
                  urllib.parse.quote(ticker) + "?apikey=" + urllib.parse.quote(key))
        if not d:
            out["error"] = "empty"; return out
        r = d[0]
        out.update(status="OK", price=r.get("price"), pe=r.get("pe"),
                   market_cap=r.get("marketCap"), eps=r.get("eps"))
    except Exception as e:
        out["error"] = type(e).__name__
    return out

def coverage(results):
    """results: dict id->result. Counts OK / explicit gaps. No silent omission."""
    ok = [k for k, v in results.items() if isinstance(v, dict) and v.get("status") == "OK"]
    gaps = {k: v.get("status") for k, v in results.items()
            if isinstance(v, dict) and v.get("status") != "OK"}
    return {"sources_checked": len(results), "ok": len(ok), "ok_ids": ok, "gaps": gaps}

def sec_user_agent():
 return os.environ.get('SEC_USER_AGENT') or 'ModelAyin research contact@example.com'
