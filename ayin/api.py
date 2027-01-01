"""Real external APIs. Free/no-key by default; optional account keys via env (GitHub Secrets).
- Yahoo Finance chart + RSS: no key (ayin.data)
- SEC EDGAR: no key, official filings. SEC requires a descriptive User-Agent.
- Finnhub (optional): set FINNHUB_API_KEY in GitHub Secrets to enrich quote/news.
  Without a key this returns NA_NO_KEY explicitly; nothing is invented.
Never commit keys to the repo. Keys live only in GitHub Secrets / local env."""
import json, os, urllib.request, urllib.parse
from datetime import datetime, timezone

SEC_UA = {"User-Agent": os.environ.get("SEC_USER_AGENT", "ModelAyin research contact@example.com"),
          "Accept-Encoding": "gzip"}
_cik_cache = {}

def _get_json(url, headers, timeout=20):
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
        if r.headers.get("Content-Encoding") == "gzip":
            import gzip; raw = gzip.decompress(raw)
        return json.loads(raw)

def sec_cik(ticker):
    if not _cik_cache:
        d = _get_json("https://www.sec.gov/files/company_tickers.json", SEC_UA)
        for v in d.values():
            _cik_cache[v["ticker"].upper()] = int(v["cik_str"])
    return _cik_cache.get(ticker.upper())

def sec_recent_filings(ticker, limit=5):
    """Latest EDGAR filings (8-K/10-Q/10-K/Form 4...) with dates + links."""
    out = {"source": "sec-edgar", "status": "NA_NO_SOURCE", "items": [],
           "fetched_at": datetime.now(timezone.utc).isoformat()}
    try:
        cik = sec_cik(ticker)
        if not cik:
            out["error"] = "ticker_not_in_edgar"; return out
        d = _get_json(f"https://data.sec.gov/submissions/CIK{cik:010d}.json", SEC_UA)
        rec = d["filings"]["recent"]
        for form, date, acc, doc in zip(rec["form"], rec["filingDate"],
                                        rec["accessionNumber"], rec["primaryDocument"]):
            if form not in ("8-K", "10-Q", "10-K", "4", "6-K", "20-F", "S-1", "424B3"):
                continue
            acc_nodash = acc.replace("-", "")
            out["items"].append({"form": form, "date": date,
                "link": f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc_nodash}/{doc}"})
            if len(out["items"]) >= limit:
                break
        out.update(status="OK", cik=cik, company=d.get("name"))
    except Exception as e:
        out["error"] = type(e).__name__
    return out

def finnhub_quote(ticker):
    """Optional account API. Requires FINNHUB_API_KEY env / GitHub Secret."""
    key = os.environ.get("FINNHUB_API_KEY", "").strip()
    if not key:
        return {"source": "finnhub", "status": "NA_NO_KEY"}
    try:
        url = ("https://finnhub.io/api/v1/quote?symbol=" +
               urllib.parse.quote(ticker) + "&token=" + urllib.parse.quote(key))
        d = _get_json(url, {"User-Agent": "ModelAyin/1.1"}, timeout=15)
        if not d.get("c"):
            return {"source": "finnhub", "status": "NA_NO_SOURCE"}
        return {"source": "finnhub", "status": "OK", "price": d["c"],
                "prev_close": d.get("pc"), "day_change_pct": d.get("dp"),
                "fetched_at": datetime.now(timezone.utc).isoformat()}
    except Exception as e:
        return {"source": "finnhub", "status": "NA_NO_SOURCE", "error": type(e).__name__}

def api_status():
    return {"yahoo_chart": "no_key", "yahoo_rss": "no_key", "sec_edgar": "no_key",
            "finnhub": "key_configured" if os.environ.get("FINNHUB_API_KEY") else "NA_NO_KEY (optional)"}



# 8 API sources (ayin.api_sources): status only, never key material.
def api_status():
    from . import api_sources
    status = {"yahoo_chart": "no_key", "yahoo_rss": "no_key", "sec_edgar": "no_key"}
    status.update(api_sources.api_status())
    return status
