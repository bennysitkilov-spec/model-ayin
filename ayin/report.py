"""Hebrew daily report (markdown) from scan + sectors + shadow. Facts only, gaps explicit.

Includes all 8 API sources: per-candidate source+available_ts records and a
per-source summary (OK/NA counts, latest available_ts, calls vs budget).
NA_* means the datum is missing for the stated reason; it is never invented.
"""
from datetime import datetime, timezone

API_SOURCES = ("alphavantage", "finnhub", "fmp", "fred", "massive",
               "tiingo", "tradytics", "twelvedata")


def _api_line(r):
    recs = r.get("api_sources") or []
    if not recs:
        return "   API: NA_NOT_ENRICHED (לא נשלף למועמד זה)"
    parts = []
    for rec in recs:
        parts.append(f"{rec.get('source')}={rec.get('status')}@{rec.get('available_ts')}")
    return "   API: " + " | ".join(parts)


def build(scan_out, sectors, shadow, api_status):
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines = [f"# מודל ע — דוח יומי {now}", "",
             "פסק קודם: רשימת מועמדות בלבד, לא הוראת קנייה. אישור/ביטול בסגירה רשמית בלבד.", ""]
    lines += ["## סקטורים (חוזק יחסי מול SPY)", ""]
    for etf, s in list(sectors.items())[:5]:
        if s.get("status") == "OK":
            lines.append(f"- {s['sector']} ({etf}): RS20 {s['rs20']:+.2f} RS60 {s['rs60']:+.2f} RS120 {s['rs120']:+.2f}")
    macro = scan_out.get("macro_fred") or {}
    if macro:
        series = (macro.get("data") or {}).get("series") or {}
        vals = ", ".join(f"{k}={v.get('value')} ({v.get('date')})" for k, v in series.items())
        lines += ["", "## מאקרו (FRED)", "",
                  f"- source=fred status={macro.get('status')} available_ts={macro.get('available_ts')} "
                  f"provider_ts={macro.get('provider_ts')}: {vals or 'NA'}"]
    lines += ["", "## מועמדות", ""]
    shown = [r for r in scan_out["results"] if r["verdict"] != "NO_SIGNAL"][:20]
    if not shown:
        lines.append("- אין איתות היום. זה ממצא, לא כשל.")
    for i, r in enumerate(shown, 1):
        plan = r.get("plan") or {}
        lines.append(f"{i}. **{r['ticker']}** ${r.get('price')} {r['verdict']} "
                     f"פריצה {r['scores'].get('breakout')} ערך {r['scores'].get('value')} "
                     f"חדשות {r['scores'].get('news')} | ביטול ${plan.get('stop')} יעד ${plan.get('target_2r')} "
                     f"| as_of {r.get('as_of')} מקור {r.get('source')} available_ts {r.get('available_ts')}")
        lines.append(_api_line(r))
        sec = (r.get("sec") or {}).get("items") or []
        if sec:
            lines.append(f"   SEC אחרון: {sec[0]['form']} {sec[0]['date']} {sec[0]['link']}")
    lines += ["", "## Shadow / יומן", "", f"- {shadow}", "",
              "## מקורות API (8) וחוסרים", "",
              "| source | key | OK | NA | NA statuses | available_ts | calls/budget | min_interval_s |",
              "|---|---|---|---|---|---|---|---|"]
    summary = scan_out.get("api_sources") or {}
    for source in API_SOURCES:
        s = summary.get(source) or {}
        lines.append(f"| {source} | {s.get('key', 'NA')} | {s.get('ok', 0)} | {s.get('na', 0)} | "
                     f"{', '.join(s.get('na_statuses') or []) or '-'} | {s.get('available_ts')} | "
                     f"{s.get('calls_used')}/{s.get('budget')} | {s.get('min_interval_s')} |")
    lines += ["",
              f"- API status: {api_status}",
              f"- שגיאות סריקה: {len(scan_out.get('errors', []))} (מפורט ב-scan.json)",
              "- נתון חסר מסומן NA_NO_KEY / NA_EMPTY / NA_HTTP_* / NA_RATE_BUDGET / NA_NOT_ENRICHED, לא מומצא.",
              "- available_ts הוא מועד הזמינות לנו (UTC); provider_ts ב-scan.json הוא חותמת המקור.",
              "- Forward PE עלול להיחסם ב-Yahoo; אז ציון ערך הוא פרוקסי בלבד.", ""]
    return "\n".join(lines)
