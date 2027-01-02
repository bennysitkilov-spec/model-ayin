#!/usr/bin/env python3
"""Build data/sectors.json + data/sectors_coverage.md for the universe.

Stable, keyless sources, in order (first hit wins, provenance kept):
 1. Wikipedia constituent tables (GICS sector + sub-industry):
    S&P 500 / 400 / 600 constituent lists.
 2. SEC EDGAR (official): company_tickers.json -> submissions SIC
    code/description, mapped to the canonical taxonomy below.
 3. Yahoo quoteSummary assetProfile via ayin.data.fetch_fundamentals
    (best-effort only; known to be rate-limited -> explicit NA).
No sector is invented: tickers no source resolves stay in `missing`
in the coverage report. Stdlib only. Usage:
  python3 scripts/build_sectors.py [--min-coverage 95] [--no-yahoo]
"""
import argparse, collections, datetime, html, json, os, re, sys, time
import urllib.request
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from ayin.sectors import CANONICAL, normalize_sector

ROOT = os.path.join(os.path.dirname(__file__), "..")
# Empty secret in Actions must not blank the UA (SEC answers 403).
UA = {"User-Agent": os.environ.get("SEC_USER_AGENT")
      or "ModelAyin research contact@example.com"}
WIKI = [("wikipedia-sp500", "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"),
        ("wikipedia-sp400", "https://en.wikipedia.org/wiki/List_of_S%26P_400_companies"),
        ("wikipedia-sp600", "https://en.wikipedia.org/wiki/List_of_S%26P_600_companies")]

def get(url, timeout=30):
    req = urllib.request.Request(url, headers={**UA, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")

def clean(cell):
    cell = re.sub(r"<[^>]+>", " ", cell)
    return " ".join(html.unescape(cell).split())

def wiki_sectors(url):
    """Parse any wikitable whose header has Symbol/Ticker + GICS Sector."""
    page, out = get(url), {}
    for table in re.findall(r"<table[^>]*>(.*?)</table>", page, re.S | re.I):
        rows = re.findall(r"<tr[^>]*>(.*?)</tr>", table, re.S | re.I)
        if not rows: continue
        head = [clean(c).lower() for c in
                re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", rows[0], re.S | re.I)]
        sym = next((i for i, h in enumerate(head)
                    if h in ("symbol", "ticker")), None)
        sec = next((i for i, h in enumerate(head) if "gics sector" in h), None)
        ind = next((i for i, h in enumerate(head)
                    if "sub-industry" in h or "sub industry" in h), None)
        if sym is None or sec is None: continue
        for row in rows[1:]:
            cells = [clean(c) for c in
                     re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", row, re.S | re.I)]
            if len(cells) <= max(sym, sec): continue
            ticker = cells[sym].upper().replace(".", "-")
            sector = normalize_sector(cells[sec])
            if ticker and sector:
                out[ticker] = {"sector": sector,
                    "industry": cells[ind] if ind is not None and len(cells) > ind else None}
    return out

# SEC SIC -> canonical. Keyword rules first (description is specific),
# then SIC division ranges as fallback.
_KEYWORDS = [
 ("Health", ("pharmaceutical", "biological", "biotech", "medical", "hospital",
             "health", "surgical", "dental", "ophthalmic", "diagnostic")),
 ("RealEstate", ("real estate", "reit")),
 ("Energy", ("oil", "gas", "petroleum", "drilling", "coal", "pipeline")),
 ("Utilities", ("electric services", "electric & other", "water supply",
                "natural gas distribution", "cogeneration")),
 ("Financials", ("bank", "insurance", "securities", "investment", "credit",
                 "finance", "savings", "broker", "asset management")),
 ("Communication", ("telephone", "broadcasting", "cable", "publishing",
                    "motion picture", "communications", "advertising")),
 ("Technology", ("software", "computer", "semiconductor", "electronic",
                 "information technology", "data processing", "internet")),
 ("ConsumerStaples", ("food", "beverage", "tobacco", "grocery", "soap",
                      "household products", "farm products")),
 ("Materials", ("chemical", "mining", "metal", "steel", "paper", "lumber",
                "gold", "silver", "copper", "plastics", "glass", "cement")),
 ("ConsumerDisc", ("restaurant", "hotel", "retail", "apparel", "automotive",
                   "motor vehicle", "amusement", "jewelry", "footwear", "toy")),
 ("Industrials", ("aerospace", "defense", "machinery", "transportation",
                  "airline", "railroad", "construction", "industrial",
                  "engineering", "waste", "air transport", "trucking"))]
_RANGES = [(100, 999, "ConsumerStaples"), (1000, 1499, "Materials"),
 (1500, 1799, "Industrials"), (2000, 2199, "ConsumerStaples"),
 (2200, 2399, "ConsumerDisc"), (2400, 2699, "Materials"),
 (2700, 2799, "Communication"), (2800, 2899, "Materials"),
 (2900, 2999, "Energy"), (3000, 3299, "Materials"),
 (3300, 3499, "Materials"), (3500, 3699, "Technology"),
 (3700, 3799, "Industrials"), (3800, 3899, "Health"),
 (3900, 3999, "ConsumerDisc"), (4000, 4799, "Industrials"),
 (4800, 4899, "Communication"), (4900, 4999, "Utilities"),
 (5000, 5199, "Industrials"), (5200, 5999, "ConsumerDisc"),
 (6000, 6799, "Financials"), (7000, 7999, "ConsumerDisc"),
 (8000, 8099, "Health"), (8200, 8999, "Industrials")]

def sic_sector(sic, description):
    desc = (description or "").lower()
    for sector, words in _KEYWORDS:
        if any(w in desc for w in words): return sector
    try: code = int(sic)
    except (TypeError, ValueError): return None
    return next((s for lo, hi, s in _RANGES if lo <= code <= hi), None)

def sec_sectors(missing):
    tickers = json.loads(get("https://www.sec.gov/files/company_tickers.json"))
    cik = {v["ticker"].upper(): int(v["cik_str"]) for v in tickers.values()}
    out = {}
    for ticker in missing:
        if ticker not in cik: continue
        try:
            doc = json.loads(get("https://data.sec.gov/submissions/CIK%010d.json"
                                 % cik[ticker]))
        except Exception as e:
            print("SEC", ticker, type(e).__name__); continue
        sector = sic_sector(doc.get("sic"), doc.get("sicDescription"))
        if sector:
            out[ticker] = {"sector": sector,
                           "industry": doc.get("sicDescription")}
        time.sleep(0.12)  # SEC fair-access: <=10 req/s
    return out

def should_write(pct, min_coverage, out_exists, found_count):
    # Never write an empty map: 0% must not overwrite/create sectors.json
    # even when no file exists yet or --min-coverage 0 was passed.
    return bool(found_count) and pct > 0 and (pct >= min_coverage or not out_exists)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--universe", default=os.path.join(ROOT, "data/universe.txt"))
    ap.add_argument("--out", default=os.path.join(ROOT, "data/sectors.json"))
    ap.add_argument("--report", default=os.path.join(ROOT, "data/sectors_coverage.md"))
    ap.add_argument("--min-coverage", type=float, default=95.0)
    ap.add_argument("--no-yahoo", action="store_true")
    a = ap.parse_args()
    universe = [l.strip().upper() for l in open(a.universe) if l.strip()]
    universe = list(dict.fromkeys(universe))
    found, notes = {}, []
    for name, url in WIKI:
        try:
            rows = wiki_sectors(url)
        except Exception as e:
            notes.append(f"{name}: FAILED {type(e).__name__}: {e}"); continue
        added = 0
        for t in universe:
            if t in rows and t not in found:
                found[t] = {**rows[t], "source": name}; added += 1
        notes.append(f"{name}: {len(rows)} rows, +{added} universe tickers")
    missing = [t for t in universe if t not in found]
    if missing:
        try:
            rows = sec_sectors(missing)
            for t, rec in rows.items(): found[t] = {**rec, "source": "sec-edgar-sic"}
            notes.append(f"sec-edgar-sic: +{len(rows)} of {len(missing)} missing")
        except Exception as e:
            notes.append(f"sec-edgar-sic: FAILED {type(e).__name__}: {e}")
    missing = [t for t in universe if t not in found]
    if missing and not a.no_yahoo:
        from ayin.data import fetch_fundamentals
        added = 0
        for t in missing:
            try: f = fetch_fundamentals(t)
            except Exception: f = {}
            sector = normalize_sector((f or {}).get("sector"))
            if sector:
                found[t] = {"sector": sector, "industry": f.get("industry"),
                            "source": "yahoo-assetprofile"}; added += 1
        notes.append(f"yahoo-assetprofile: +{added} of {len(missing)} missing")
    missing = [t for t in universe if t not in found]
    pct = round(100.0 * len(found) / len(universe), 2) if universe else 0.0
    by_sector = collections.Counter(r["sector"] for r in found.values())
    by_source = collections.Counter(r["source"] for r in found.values())
    now = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    doc = {"_meta": {"generated_at": now, "universe": len(universe),
                     "covered": len(found), "coverage_pct": pct,
                     "missing": missing, "by_sector": dict(sorted(by_sector.items())),
                     "by_source": dict(sorted(by_source.items())), "notes": notes,
                     "taxonomy": list(CANONICAL),
                     "sources": [u for _, u in WIKI] +
                                ["https://www.sec.gov/files/company_tickers.json",
                                 "https://data.sec.gov/submissions/CIK##########.json"]},
           "sectors": {t: found[t] for t in universe if t in found}}
    if should_write(pct, a.min_coverage, os.path.exists(a.out), len(found)):
        with open(a.out, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, indent=1, ensure_ascii=False); fh.write("\n")
    else:  # never overwrite a good map with a degraded rebuild
        print(f"keeping existing {a.out}; rebuild coverage {pct}% too low")
    lines = ["# Sectors coverage", "", f"- Generated: {now}",
             f"- Universe: {len(universe)} tickers (data/universe.txt)",
             f"- Covered: {len(found)} ({pct}%)", f"- Missing: {len(missing)}",
             "", "## By source", ""]
    lines += [f"- {s}: {n}" for s, n in sorted(by_source.items())]
    lines += ["", "## By sector", ""]
    lines += [f"- {s}: {by_sector.get(s, 0)}" for s in CANONICAL]
    lines += ["", "## Missing (NA_NO_SOURCE, not invented)", "",
              ", ".join(missing) if missing else "none",
              "", "## Build notes", ""] + [f"- {n}" for n in notes] + [""]
    with open(a.report, "w", encoding="utf-8") as fh: fh.write("\n".join(lines))
    print("\n".join(notes))
    print(f"coverage {len(found)}/{len(universe)} = {pct}% missing={missing}")
    print("by_sector", dict(sorted(by_sector.items())))
    if pct < a.min_coverage or not found:
        print(f"FAIL coverage {pct}% < {a.min_coverage}%"); return 1
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
