"""Canonical sector taxonomy + data/sectors.json loader.

One taxonomy for scanner (sector ETFs), backtest (sector stop / cap)
and the generated file. Raw names from GICS/Wikipedia, Yahoo, Nasdaq
and SEC SIC descriptions are normalised to the 11 canonical names
below -- the same names scanner.SECTOR_ETFS already used.
File format (scripts/build_sectors.py):
  {"_meta": {...}, "sectors": {"AAPL": {"sector": "Technology",
   "industry": "...", "source": "wikipedia-sp500"}}}
A flat {ticker: sector} dict is also accepted (legacy).
"""
import json, os

CANONICAL = ("Technology", "Communication", "ConsumerDisc",
             "ConsumerStaples", "Energy", "Financials", "Health",
             "Industrials", "Materials", "RealEstate", "Utilities")
SECTOR_ETF = {"Technology": "XLK", "Communication": "XLC",
              "ConsumerDisc": "XLY", "ConsumerStaples": "XLP",
              "Energy": "XLE", "Financials": "XLF", "Health": "XLV",
              "Industrials": "XLI", "Materials": "XLB",
              "RealEstate": "XLRE", "Utilities": "XLU"}
_ALIASES = {
 "information technology": "Technology", "technology": "Technology",
 "communication services": "Communication", "communication": "Communication",
 "telecommunications": "Communication", "telecom": "Communication",
 "consumer discretionary": "ConsumerDisc", "consumer cyclical": "ConsumerDisc",
 "consumerdisc": "ConsumerDisc", "consumer staples": "ConsumerStaples",
 "consumer defensive": "ConsumerStaples", "consumerstaples": "ConsumerStaples",
 "energy": "Energy", "financials": "Financials",
 "financial services": "Financials", "finance": "Financials",
 "health care": "Health", "healthcare": "Health", "health": "Health",
 "industrials": "Industrials", "industrial": "Industrials",
 "materials": "Materials", "basic materials": "Materials",
 "real estate": "RealEstate", "realestate": "RealEstate",
 "utilities": "Utilities", "utility": "Utilities"}
DEFAULT_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "sectors.json")

def normalize_sector(raw):
    if not raw: return None
    s = " ".join(str(raw).strip().lower().replace("-", " ").split())
    return _ALIASES.get(s) or _ALIASES.get(s.replace(" ", ""))

def load_sector_records(path=None):
    """{ticker: {sector, industry, source}}; {} if file missing/bad."""
    try:
        with open(path or DEFAULT_PATH, encoding="utf-8") as fh: doc = json.load(fh)
    except (OSError, ValueError):
        return {}
    rows = doc.get("sectors", doc) if isinstance(doc, dict) else {}
    out = {}
    for ticker, rec in rows.items():
        if ticker.startswith("_"): continue
        if isinstance(rec, str): rec = {"sector": rec}
        sector = normalize_sector((rec or {}).get("sector"))
        if sector:
            out[str(ticker).upper()] = {"sector": sector,
                "industry": (rec or {}).get("industry"),
                "source": (rec or {}).get("source")}
    return out

def load_sectors(tickers=None, path=None):
    """{ticker: canonical sector}; optionally restricted to tickers."""
    m = {t: r["sector"] for t, r in load_sector_records(path).items()}
    if tickers is not None:
        m = {t: m[t] for t in (str(x).upper() for x in tickers) if t in m}
    return m

def sector_of(ticker, fallback_raw=None, path=None):
    return (load_sectors(path=path).get(str(ticker).upper())
            or normalize_sector(fallback_raw))

def coverage(tickers, path=None):
    tickers = [str(t).upper() for t in tickers]
    have = load_sectors(tickers, path)
    missing = [t for t in tickers if t not in have]
    return {"total": len(tickers), "covered": len(have), "missing": missing,
            "pct": round(100.0 * len(have) / len(tickers), 2) if tickers else 0.0}
