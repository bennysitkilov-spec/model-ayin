"""Hebrew daily report (markdown) from scan + sectors + shadow. Facts only, gaps explicit."""
from datetime import datetime, timezone

def build(scan_out, sectors, shadow, api_status):
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines = [f"# מודל ע — דוח יומי {now}", "",
             "פסק קודם: רשימת מועמדות בלבד, לא הוראת קנייה. אישור/ביטול בסגירה רשמית בלבד.", ""]
    lines += ["## סקטורים (חוזק יחסי מול SPY)", ""]
    for etf, s in list(sectors.items())[:5]:
        if s.get("status") == "OK":
            lines.append(f"- {s['sector']} ({etf}): RS20 {s['rs20']:+.2f} RS60 {s['rs60']:+.2f} RS120 {s['rs120']:+.2f}")
    lines += ["", "## מועמדות", ""]
    shown = [r for r in scan_out["results"] if r["verdict"] != "NO_SIGNAL"][:20]
    if not shown:
        lines.append("- אין איתות היום. זה ממצא, לא כשל.")
    for i, r in enumerate(shown, 1):
        plan = r.get("plan") or {}
        lines.append(f"{i}. **{r['ticker']}** ${r.get('price')} {r['verdict']} "
                     f"פריצה {r['scores'].get('breakout')} ערך {r['scores'].get('value')} "
                     f"חדשות {r['scores'].get('news')} | ביטול ${plan.get('stop')} יעד ${plan.get('target_2r')} "
                     f"| as_of {r.get('as_of')} מקור {r.get('source')}")
        sec = (r.get("sec") or {}).get("items") or []
        if sec:
            lines.append(f"   SEC אחרון: {sec[0]['form']} {sec[0]['date']} {sec[0]['link']}")
    lines += ["", "## Shadow / יומן", "", f"- {shadow}", "",
              "## מקורות וחוסרים", "",
              f"- API: {api_status}",
              f"- שגיאות סריקה: {len(scan_out.get('errors', []))} (מפורט ב-scan.json)",
              "- נתון חסר מסומן NA_NO_SOURCE / NA_NO_KEY, לא מומצא.",
              "- Forward PE עלול להיחסם ב-Yahoo; אז ציון ערך הוא פרוקסי בלבד.", ""]
    return "\n".join(lines)
