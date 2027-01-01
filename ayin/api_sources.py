"""All 8 external API sources for the daily scanner.

Every record carries `source` and `available_ts` (UTC ISO-8601, the moment
the data became available to us). Missing key / HTTP error / rate limit /
empty payload => status NA_* with data=None; nothing is fabricated.
Keys are read from the environment only and are never printed, logged or
embedded in records (error records carry only the exception type name).
Per-source rate limits: minimum interval between calls plus a per-run
call budget, both overridable via AYIN_RATE_<SOURCE>_MIN_INTERVAL_S and
AYIN_RATE_<SOURCE>_BUDGET.
"""
import os
import time
from datetime import datetime, timezone

import requests

# source -> (env var, min interval seconds, per-run call budget)
# Intervals are conservative for free tiers (Alpha Vantage/Massive 5/min,
# Twelve Data 8/min, Finnhub 60/min); budgets keep one daily run bounded.
SOURCES = {
    "alphavantage": ("ALPHAVANTAGE_API_KEY", 12.5, 20),
    "finnhub": ("FINNHUB_API_KEY", 1.1, 50),
    "fmp": ("FMP_API_KEY", 1.0, 50),
    "fred": ("FRED_API_KEY", 0.6, 20),
    "massive": ("MASSIVE_API_KEY", 12.5, 20),
    "tiingo": ("TIINGO_API_KEY", 1.0, 50),
    "tradytics": ("TRADYTICS_API_KEY", 2.0, 20),
    "twelvedata": ("TWELVEDATA_API_KEY", 8.0, 20),
}
FRED_SERIES = ("DGS10", "VIXCLS", "DFF")


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _env_float(name, default):
    try:
        return float(os.environ[name])
    except (KeyError, ValueError):
        return default


class _Limiter:
    def __init__(self, source):
        env, interval, budget = SOURCES[source]
        self.env = env
        self.interval = _env_float(f"AYIN_RATE_{source.upper()}_MIN_INTERVAL_S", interval)
        self.budget = int(_env_float(f"AYIN_RATE_{source.upper()}_BUDGET", budget))
        self.used = 0
        self._last = 0.0

    def acquire(self):
        if self.used >= self.budget:
            return False
        wait = self.interval - (time.monotonic() - self._last)
        if self._last and wait > 0:
            time.sleep(wait)
        self._last = time.monotonic()
        self.used += 1
        return True


_LIMITERS = {}
_CACHE = {}


def _limiter(source):
    if source not in _LIMITERS:
        _LIMITERS[source] = _Limiter(source)
    return _LIMITERS[source]


def reset_state():
    _LIMITERS.clear()
    _CACHE.clear()


def _record(source, symbol, status, data=None, reason=None, provider_ts=None):
    lim = _limiter(source)
    return {
        "source": source,
        "symbol": symbol,
        "status": status,
        "available_ts": _now(),
        "provider_ts": provider_ts,
        "data": data,
        "reason": reason,
        "calls_used": lim.used,
        "budget": lim.budget,
        "min_interval_s": lim.interval,
    }


def _fetch(source, symbol, url, parse, params=None, headers=None):
    """GET with rate limit + one retry on 429/5xx. parse(json)->(data, provider_ts) or None."""
    key = os.environ.get(SOURCES[source][0], "").strip()
    if not key:
        return _record(source, symbol, "NA_NO_KEY", reason="env var not set")
    cache_key = (source, symbol, url, tuple(sorted((k, str(v)) for k, v in (params or {}).items() if k.lower() not in ("apikey", "api_key", "token"))))
    if cache_key in _CACHE:
        return dict(_CACHE[cache_key])
    lim = _limiter(source)
    result = None
    for attempt in (1, 2):
        if not lim.acquire():
            result = _record(source, symbol, "NA_RATE_BUDGET",
                             reason=f"per-run budget {lim.budget} exhausted")
            break
        try:
            resp = requests.get(url, params=params, headers=headers, timeout=20)
        except Exception as exc:  # never str(exc): it may contain the key in the URL
            result = _record(source, symbol, "NA_ERROR", reason=type(exc).__name__)
            break
        if resp.status_code == 429 or resp.status_code >= 500:
            if attempt == 1:
                retry_after = resp.headers.get("Retry-After", "")
                delay = float(retry_after) if retry_after.isdigit() else lim.interval
                time.sleep(min(max(delay, lim.interval), 30.0))
                continue
            result = _record(source, symbol, f"NA_HTTP_{resp.status_code}",
                             reason="rate limited or server error after retry")
            break
        if resp.status_code != 200:
            result = _record(source, symbol, f"NA_HTTP_{resp.status_code}",
                             reason="non-200 response")
            break
        try:
            payload = resp.json()
        except Exception as exc:
            result = _record(source, symbol, "NA_ERROR", reason=type(exc).__name__)
            break
        try:
            parsed = parse(payload)
        except Exception as exc:
            result = _record(source, symbol, "NA_ERROR", reason=type(exc).__name__)
            break
        if parsed is None:
            result = _record(source, symbol, "NA_EMPTY", reason="empty or unusable payload")
        else:
            data, provider_ts = parsed
            result = _record(source, symbol, "OK", data=data, provider_ts=provider_ts)
        break
    _CACHE[cache_key] = result
    return dict(result)


def _key(source):
    return os.environ.get(SOURCES[source][0], "").strip()


def alphavantage(symbol):
    def parse(p):
        if not isinstance(p, dict) or not p.get("feed"):
            return None
        scores, headlines, latest = [], [], None
        for item in p["feed"][:5]:
            for ts in item.get("ticker_sentiment") or []:
                if ts.get("ticker") == symbol:
                    try:
                        scores.append(float(ts["ticker_sentiment_score"]))
                    except (KeyError, TypeError, ValueError):
                        pass
            headlines.append(item.get("title"))
            latest = max(latest or "", item.get("time_published") or "")
        if not scores and not headlines:
            return None
        data = {"articles": len(p["feed"]),
                "avg_ticker_sentiment": round(sum(scores) / len(scores), 4) if scores else None,
                "headlines": [h for h in headlines if h][:3]}
        return data, latest or None
    return _fetch("alphavantage", symbol, "https://www.alphavantage.co/query", parse,
                  params={"function": "NEWS_SENTIMENT", "tickers": symbol,
                          "limit": 5, "sort": "LATEST", "apikey": _key("alphavantage")})


def finnhub(symbol):
    def parse(p):
        if not isinstance(p, dict) or not p.get("c"):
            return None
        ts = p.get("t")
        provider_ts = (datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="seconds")
                       if ts else None)
        return {k: p.get(k) for k in ("c", "d", "dp", "h", "l", "o", "pc")}, provider_ts
    return _fetch("finnhub", symbol, "https://finnhub.io/api/v1/quote", parse,
                  params={"symbol": symbol},
                  headers={"X-Finnhub-Token": _key("finnhub")})


def fmp(symbol):
    def parse(p):
        row = p[0] if isinstance(p, list) and p else p if isinstance(p, dict) else None
        if not row or row.get("price") is None:
            return None
        data = {k: row.get(k) for k in
                ("price", "change", "changePercentage", "volume", "marketCap", "exchange")}
        return data, row.get("timestamp")
    return _fetch("fmp", symbol, "https://financialmodelingprep.com/stable/quote", parse,
                  params={"symbol": symbol, "apikey": _key("fmp")})


def fred_macro():
    """Macro context (10Y, VIX, fed funds), fetched once per run, shared by candidates."""
    if "fred_macro" in _CACHE:
        return dict(_CACHE["fred_macro"])
    if not _key("fred"):
        rec = _record("fred", "MACRO", "NA_NO_KEY", reason="env var not set")
        _CACHE["fred_macro"] = rec
        return dict(rec)
    data, gaps, latest = {}, [], None
    for series in FRED_SERIES:
        def parse(p, series=series):
            obs = (p or {}).get("observations") or []
            for o in obs:
                if o.get("value") not in (None, ".", ""):
                    return {"date": o.get("date"), "value": float(o["value"])}, o.get("date")
            return None
        rec = _fetch("fred", series,
                     "https://api.stlouisfed.org/fred/series/observations", parse,
                     params={"series_id": series, "api_key": _key("fred"),
                             "file_type": "json", "sort_order": "desc", "limit": 5})
        if rec["status"] == "OK":
            data[series] = rec["data"]
            latest = max(latest or "", rec["provider_ts"] or "")
        else:
            gaps.append(f"{series}:{rec['status']}")
    if data:
        rec = _record("fred", "MACRO", "OK", data={"series": data, "gaps": gaps},
                      provider_ts=latest or None)
    else:
        rec = _record("fred", "MACRO", "NA_EMPTY", reason="; ".join(gaps) or "no series")
    _CACHE["fred_macro"] = rec
    return dict(rec)


def massive(symbol):
    def parse(p):
        rows = (p or {}).get("results") or []
        if not rows:
            return None
        r = rows[0]
        ts = r.get("t")
        provider_ts = (datetime.fromtimestamp(ts / 1000, timezone.utc).isoformat(timespec="seconds")
                       if ts else None)
        return {k: r.get(k) for k in ("o", "h", "l", "c", "v", "vw")}, provider_ts
    return _fetch("massive", symbol,
                  f"https://api.massive.com/v2/aggs/ticker/{symbol}/prev", parse,
                  params={"adjusted": "true"},
                  headers={"Authorization": f"Bearer {_key('massive')}"})


def tiingo(symbol):
    def parse(p):
        row = p[0] if isinstance(p, list) and p else p if isinstance(p, dict) else None
        if not row or row.get("last") is None:
            return None
        data = {k: row.get(k) for k in ("last", "prevClose", "open", "high", "low", "volume")}
        return data, row.get("timestamp")
    return _fetch("tiingo", symbol, f"https://api.tiingo.com/iex/{symbol}", parse,
                  headers={"Authorization": f"Token {_key('tiingo')}",
                           "Content-Type": "application/json"})


def tradytics(symbol):
    def parse(p):
        if not p:
            return None
        if isinstance(p, dict):
            scalars = {k: v for k, v in p.items()
                       if isinstance(v, (int, float, str, bool)) and k != "apiKey"}
            data = {"fields": scalars, "keys": sorted(p.keys())[:20]}
            provider_ts = p.get("timestamp") or p.get("date") or p.get("as_of")
            return data, str(provider_ts) if provider_ts else None
        if isinstance(p, list):
            return {"rows": len(p)}, None
        return None
    return _fetch("tradytics", symbol,
                  "https://api.tradytics.com/api/public/v1/options/exposure", parse,
                  params={"symbol": symbol, "apiKey": _key("tradytics")})


def twelvedata(symbol):
    def parse(p):
        if not isinstance(p, dict) or p.get("status") == "error" or not p.get("close"):
            return None
        data = {k: p.get(k) for k in
                ("close", "percent_change", "volume", "exchange", "is_market_open")}
        return data, p.get("datetime")
    return _fetch("twelvedata", symbol, "https://api.twelvedata.com/quote", parse,
                  params={"symbol": symbol},
                  headers={"Authorization": f"apikey {_key('twelvedata')}"})


FETCHERS = {
    "alphavantage": alphavantage,
    "finnhub": finnhub,
    "fmp": fmp,
    "massive": massive,
    "tiingo": tiingo,
    "tradytics": tradytics,
    "twelvedata": twelvedata,
}


def fetch_all(symbol):
    """One record per source (all 8), in SOURCES order. FRED is shared macro."""
    records = []
    for source in SOURCES:
        if source == "fred":
            rec = fred_macro()
            rec = dict(rec, symbol=symbol)
        else:
            rec = FETCHERS[source](symbol)
        records.append(rec)
    return records


def enrich_candidates(results, top_n=None):
    """Attach api_sources to the top candidates; explicit NA for the next ones shown."""
    if top_n is None:
        top_n = int(_env_float("AYIN_API_TOP_N", 5))
    for i, cand in enumerate(results):
        symbol = cand.get("ticker")
        if i < top_n:
            cand["api_sources"] = fetch_all(symbol)
        elif i < 20:
            cand["api_sources"] = [
                _record(s, symbol, "NA_NOT_ENRICHED",
                        reason=f"outside top {top_n} API enrichment (rate budget)")
                for s in SOURCES]
        else:
            cand["api_sources"] = []
        cand["sources_used"] = [r["source"] for r in cand["api_sources"]
                                if r["status"] == "OK"]
        cand["available_ts"] = max((r["available_ts"] for r in cand["api_sources"]),
                                   default=None)
    return summarize(results)


def summarize(results):
    summary = {}
    for source in SOURCES:
        recs = [r for c in results for r in c.get("api_sources", [])
                if r["source"] == source and r["status"] != "NA_NOT_ENRICHED"]
        lim = _limiter(source)
        summary[source] = {
            "source": source,
            "key": "SET" if _key(source) else "MISSING",
            "ok": sum(1 for r in recs if r["status"] == "OK"),
            "na": sum(1 for r in recs if r["status"] != "OK"),
            "na_statuses": sorted({r["status"] for r in recs if r["status"] != "OK"}),
            "available_ts": max((r["available_ts"] for r in recs), default=None),
            "calls_used": lim.used,
            "budget": lim.budget,
            "min_interval_s": lim.interval,
        }
    return summary


def api_status():
    """SET/MISSING per source plus limits. Never returns key material."""
    out = {}
    for source, (env, _interval, _budget) in SOURCES.items():
        lim = _limiter(source)
        out[source] = {
            "key": "SET" if _key(source) else "MISSING",
            "env": env,
            "min_interval_s": lim.interval,
            "budget": lim.budget,
            "calls_used": lim.used,
        }
    return out


# --- Endpoint corrections/fallbacks (verified against scripts/test_secrets.py) ---
# Tradytics host is tradytics.com (not api.tradytics.com). Alpha Vantage news
# can be NA_EMPTY per ticker -> GLOBAL_QUOTE fallback. FMP quote can be
# NA_HTTP_402 on free plan for some symbols -> profile fallback. Tiingo IEX
# can be empty when market closed -> daily prices fallback.
_orig_fetchers = dict(FETCHERS)


def _with_fallback(primary, fallback):
    if primary["status"] == "OK" or fallback["status"] != "OK":
        return primary
    fallback = dict(fallback)
    fallback["data"] = dict(fallback["data"] or {}, fallback_from=primary["status"])
    return fallback


def alphavantage(symbol):  # noqa: F811
    primary = _orig_fetchers["alphavantage"](symbol)
    if primary["status"] == "OK":
        return primary
    def parse(p):
        q = (p or {}).get("Global Quote") or {}
        if not q.get("05. price"):
            return None
        data = {"price": q.get("05. price"), "change_percent": q.get("10. change percent"),
                "volume": q.get("06. volume")}
        return data, q.get("07. latest trading day")
    fallback = _fetch("alphavantage", symbol, "https://www.alphavantage.co/query", parse,
                      params={"function": "GLOBAL_QUOTE", "symbol": symbol,
                              "apikey": _key("alphavantage")})
    return _with_fallback(primary, fallback)


def fmp(symbol):  # noqa: F811
    primary = _orig_fetchers["fmp"](symbol)
    if primary["status"] == "OK":
        return primary
    def parse(p):
        row = p[0] if isinstance(p, list) and p else p if isinstance(p, dict) else None
        if not row or row.get("price") is None:
            return None
        return {k: row.get(k) for k in
                ("price", "companyName", "sector", "industry", "marketCap", "beta", "exchange")}, None
    fallback = _fetch("fmp", symbol, "https://financialmodelingprep.com/stable/profile", parse,
                      params={"symbol": symbol, "apikey": _key("fmp")})
    return _with_fallback(primary, fallback)


def tiingo(symbol):  # noqa: F811
    primary = _orig_fetchers["tiingo"](symbol)
    if primary["status"] == "OK":
        return primary
    def parse(p):
        if not isinstance(p, list) or not p:
            return None
        row = p[-1]
        if row.get("close") is None:
            return None
        return {k: row.get(k) for k in ("close", "adjClose", "open", "high", "low", "volume")}, row.get("date")
    fallback = _fetch("tiingo", symbol, f"https://api.tiingo.com/tiingo/daily/{symbol}/prices", parse,
                      headers={"Authorization": f"Token {_key('tiingo')}",
                               "Content-Type": "application/json"})
    return _with_fallback(primary, fallback)


def tradytics(symbol):  # noqa: F811
    def parse(p):
        if not p:
            return None
        if isinstance(p, dict):
            scalars = {k: v for k, v in p.items()
                       if isinstance(v, (int, float, str, bool)) and k != "apiKey"}
            provider_ts = p.get("timestamp") or p.get("date") or p.get("as_of")
            return {"fields": scalars, "keys": sorted(p.keys())[:20]}, \
                str(provider_ts) if provider_ts else None
        if isinstance(p, list):
            return {"rows": len(p)}, None
        return None
    return _fetch("tradytics", symbol,
                  "https://tradytics.com/api/public/v1/options/exposure", parse,
                  params={"symbol": symbol, "apiKey": _key("tradytics")})


FETCHERS.update({"alphavantage": alphavantage, "fmp": fmp,
                 "tiingo": tiingo, "tradytics": tradytics})


# Alpha Vantage: GLOBAL_QUOTE primary (news sentiment was NA_EMPTY for the
# top tickers; distinct URL also avoids the in-run cache key collision with
# the news endpoint on the same /query path). News remains the fallback.
def alphavantage(symbol):  # noqa: F811
    def parse(p):
        q = (p or {}).get("Global Quote") or {}
        if not q.get("05. price"):
            return None
        data = {"price": q.get("05. price"),
                "change_percent": q.get("10. change percent"),
                "volume": q.get("06. volume")}
        return data, q.get("07. latest trading day")
    primary = _fetch("alphavantage", symbol,
                     "https://www.alphavantage.co/query?function=GLOBAL_QUOTE", parse,
                     params={"symbol": symbol, "apikey": _key("alphavantage")})
    if primary["status"] == "OK":
        return primary
    return _with_fallback(primary, _orig_fetchers["alphavantage"](symbol))



FETCHERS["alphavantage"] = alphavantage


