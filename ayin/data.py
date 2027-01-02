"""Data layer: Yahoo Finance chart API (no key), RSS news, optional fundamentals.
Every datum carries source + fetched_at. Missing data = None/NA, never invented."""
import hashlib, json, os, re, time, urllib.request, urllib.parse, xml.etree.ElementTree as ET
from datetime import datetime, timezone

UA = {"User-Agent": "Mozilla/5.0 (ModelAyin/1.1)"}
CACHE = os.environ.get("AYIN_CACHE", os.path.join(os.path.dirname(__file__), "..", "data", "cache"))

def _get(url, timeout=20, retries=3):
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as e:
            last = e; time.sleep(1.5 * (i + 1))
    raise last

def fetch_bars(ticker, range_="2y", use_cache=True, max_age_h=12):
    """Return list of dicts date/open/high/low/close(adj)/volume, oldest first."""
    os.makedirs(CACHE, exist_ok=True)
    _safe = re.sub(r"[^A-Za-z0-9._-]", "_", f"{ticker}_{range_}").strip(".") or "ticker"; _digest = hashlib.sha256(f"{ticker}\0{range_}".encode()).hexdigest()[:12]; path = os.path.join(CACHE, f"{_safe}-{_digest}.json")
    raw = None
    if use_cache and os.path.exists(path) and time.time() - os.path.getmtime(path) < max_age_h * 3600:
        raw = open(path, "rb").read()
    if raw is None:
        url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(ticker)}"
               f"?range={range_}&interval=1d&events=div%2Csplits")
        raw = _get(url)
        open(path, "wb").write(raw)
    d = json.loads(raw)
    res = (d.get("chart", {}).get("result") or [None])[0]
    if not res or not res.get("timestamp"):
        return []
    q = res["indicators"]["quote"][0]
    adj = (res["indicators"].get("adjclose") or [{}])[0].get("adjclose") or q["close"]
    bars = []
    for i, ts in enumerate(res["timestamp"]):
        c, a = q["close"][i], adj[i]
        if c is None or a is None:
            continue
        ratio = a / c if c else 1.0  # split/dividend adjustment applied to OHLC
        bars.append({
            "date": datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d"),
            "open": (q["open"][i] or c) * ratio, "high": (q["high"][i] or c) * ratio,
            "low": (q["low"][i] or c) * ratio, "close": a,
            "volume": q["volume"][i] or 0,
        })
    return completed_bars(bars)

def fetch_fundamentals(ticker):
    """Best-effort Yahoo quoteSummary. Returns dict with None for unavailable fields."""
    out = {"forward_pe": None, "trailing_pe": None, "market_cap": None,
           "sector": None, "source": "yahoo-quoteSummary", "status": "NA_NO_SOURCE"}
    try:
        url = (f"https://query2.finance.yahoo.com/v10/finance/quoteSummary/{urllib.parse.quote(ticker)}"
               "?modules=assetProfile,defaultKeyStatistics,financialData,price")
        d = json.loads(_get(url, timeout=15))
        r = (d.get("quoteSummary", {}).get("result") or [None])[0]
        if not r:
            return out
        def raw(m, k):
            v = (r.get(m) or {}).get(k)
            return v.get("raw") if isinstance(v, dict) else v
        out.update(forward_pe=raw("defaultKeyStatistics", "forwardPE"),
                   trailing_pe=raw("defaultKeyStatistics", "trailingPE"),
                   market_cap=raw("price", "marketCap"),
                   sector=(r.get("assetProfile") or {}).get("sector"),
                   status="OK")
    except Exception as e:  # blocked/rate-limited: explicit NA, caller must not invent
        out["error"] = type(e).__name__
    return out

POS = ["beat", "beats", "raise", "raises", "upgrade", "record", "contract", "approval",
       "buyback", "growth", "wins", "award", "partnership", "guidance raised"]
NEG = ["miss", "downgrade", "lawsuit", "probe", "investigation", "cut", "layoff",
       "recall", "warning", "decline", "loss", "delay", "bankruptcy"]

def fetch_news(ticker, limit=10):
    """Yahoo RSS headlines with timestamps; keyword score 0-3, fact vs priced-in left to caller."""
    url = f"https://finance.yahoo.com/rss/headline?s={urllib.parse.quote(ticker)}"
    try:
        root = ET.fromstring(_get(url, timeout=15))
    except Exception as e:
        return {"status": "NA_NO_SOURCE", "error": type(e).__name__, "items": [], "score": 0}
    items = []
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        low = title.lower()
        score = sum(w in low for w in POS) - sum(w in low for w in NEG)
        items.append({"title": title, "link": it.findtext("link") or "",
                      "published": it.findtext("pubDate") or "", "keyword_score": score})
        if len(items) >= limit:
            break
    net = sum(i["keyword_score"] for i in items)
    return {"status": "OK" if items else "NA_NO_SOURCE", "items": items,
            "score": max(0, min(3, net)), "net_keyword": net,
            "source": "yahoo-rss", "fetched_at": datetime.now(timezone.utc).isoformat()}

def completed_bars(bars,now=None,early_close_dates=None,holidays=None):
 from zoneinfo import ZoneInfo
 et=ZoneInfo('America/New_York')
 now=now or datetime.now(et)
 if now.tzinfo is None: now=now.replace(tzinfo=et)
 now=now.astimezone(et);today=now.date().isoformat()
 close_h=13 if today in (early_close_dates or set()) else 16
 if today in (holidays or set()): return [b for b in bars if b.get('date')!=today]
 if now.hour<close_h: return [b for b in bars if b.get('date')!=today]
 return list(bars)
