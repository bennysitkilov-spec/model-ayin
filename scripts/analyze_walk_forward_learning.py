"""Learning analysis of committed walk-forward trades. No rule is changed here.
Discovery = signal years 2022-2024. Validation (untouched for candidate
selection) = 2025-2026. A candidate is proposed only if it improves
 expectancy by >=0.10R in BOTH periods, validation n>=80, validation
profit factor >=1.20, and it is not worse in more than one validation year.
Regime uses SPY close on signal_date vs its 200d SMA and 63d return
(known before next-open entry). Sector is Yahoo's current sector
(not point-in-time; flagged in the report). Stdlib + ayin.data only.
"""
import csv, json, os, random, statistics, sys
from collections import Counter, defaultdict
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from ayin import data

ROOT = os.path.join(os.path.dirname(__file__), "..")
TRADES = os.path.join(ROOT, "output", "walk_forward_trades.csv")

def stats(ts):
    if not ts: return {"n":0}
    r=[t["outcome_r"] for t in ts]; pos=sum(x for x in r if x>0); neg=-sum(x for x in r if x<0)
    return {"n":len(r),"expectancy_r":round(sum(r)/len(r),3),"total_r":round(sum(r),1),
      "win_rate":round(sum(x>0 for x in r)/len(r),3),"median_r":round(statistics.median(r),3),
      "profit_factor":round(pos/neg,3) if neg else None,
      "target_rate":round(sum(t["exit_reason"]=="target" for t in ts)/len(ts),3),
      "stop_rate":round(sum(t["exit_reason"]=="stop" for t in ts)/len(ts),3),
      "timeout_rate":round(sum(t["exit_reason"]=="timeout" for t in ts)/len(ts),3),
      "avg_hold_days":round(sum(t["hold_days"] for t in ts)/len(ts),1)}

def group(ts,key):
    d=defaultdict(list)
    for t in ts: d[str(t[key])].append(t)
    return {k:stats(v) for k,v in sorted(d.items())}

def table(title,groups):
    out=[f"\n## {title}\n","| קבוצה | n | תוחלת R | סה\"כ R | Win% | PF | יעד% | סטופ% | Timeout% | החזקה |","|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for k,s in groups.items():
        if s["n"]: out.append(f"| {k} | {s['n']} | {s['expectancy_r']:+.3f} | {s['total_r']:+.1f} | {s['win_rate']*100:.1f} | {s['profit_factor']} | {s['target_rate']*100:.1f} | {s['stop_rate']*100:.1f} | {s['timeout_rate']*100:.1f} | {s['avg_hold_days']} |")
    return out

def cluster_ci(ts,iters=2000):
    """Bootstrap resampling signal_dates (trades cluster on market days)."""
    by=defaultdict(list)
    for t in ts: by[t["signal_date"]].append(t["outcome_r"])
    days=list(by.values()); rng=random.Random(42); means=[]
    for _ in range(iters):
        vals=[x for _ in days for x in rng.choice(days)]; means.append(sum(vals)/len(vals))
    means.sort(); return [round(means[int(.025*iters)],3),round(means[int(.975*iters)],3)]

def main():
    with open(TRADES,newline="") as f: rows=list(csv.DictReader(f))
    for t in rows:
        for k in ("entry","stop","target","outcome_r","risk_pct"): t[k]=float(t[k])
        for k in ("entry_score","hold_days"): t[k]=int(float(t[k]))
        t["year"]=int(t["signal_date"][:4]); t["score_bin"]=str(t["entry_score"])
        t["risk_bin"]="<=3%" if t["risk_pct"]<=.03 else "3-5%" if t["risk_pct"]<=.05 else ">5%"
    # regime from SPY, no lookahead beyond signal_date close
    bars=data.fetch_bars("SPY",range_="10y",use_cache=False)
    closes=[b["close"] for b in bars]; regime={}
    for i,b in enumerate(bars):
        if i>=200:
            sma=sum(closes[i-199:i+1])/200; ret=closes[i]/closes[i-63]-1
            regime[b["date"]]="bull" if closes[i]>sma and ret>0 else "bear" if closes[i]<sma and ret<0 else "mixed"
    for t in rows: t["regime"]=regime.get(t["signal_date"],"unknown")
    # current sector per ticker (not point-in-time)
    sectors={}
    for tk in sorted({t["ticker"] for t in rows}):
        try: sectors[tk]=data.fetch_fundamentals(tk).get("sector") or "Unknown"
        except Exception: sectors[tk]="Unknown"
    for t in rows: t["sector"]=sectors[t["ticker"]]
    disc=[t for t in rows if t["year"]<=2024]; val=[t for t in rows if t["year"]>=2025]
    # worst sector in discovery only (n>=50), tested untouched in validation
    sec_disc={k:v for k,v in group(disc,"sector").items() if v["n"]>=50 and k!="Unknown"}
    worst=min(sec_disc,key=lambda k:sec_disc[k]["expectancy_r"]) if sec_disc else None
    cands=[("score>=90",lambda t:t["entry_score"]>=90),("score>=95",lambda t:t["entry_score"]>=95),
      ("score==100",lambda t:t["entry_score"]==100),("regime==bull",lambda t:t["regime"]=="bull"),
      ("regime!=bear",lambda t:t["regime"]!="bear"),
      ("score>=90 & regime!=bear",lambda t:t["entry_score"]>=90 and t["regime"]!="bear"),
      ("score>=90 & regime==bull",lambda t:t["entry_score"]>=90 and t["regime"]=="bull"),
      ("risk_pct<=4%",lambda t:t["risk_pct"]<=.04)]
    if worst: cands.append((f"exclude worst-discovery sector ({worst})",lambda t,w=worst:t["sector"]!=w))
    base_d,base_v=stats(disc),stats(val); cand_out=[]
    for name,fn in cands:
        cd,cv=[t for t in disc if fn(t)],[t for t in val if fn(t)]
        sd,sv=stats(cd),stats(cv)
        imp_d=round(sd.get("expectancy_r",0)-base_d["expectancy_r"],3)
        imp_v=round(sv.get("expectancy_r",0)-base_v["expectancy_r"],3)
        worse_years=0
        for y in sorted({t["year"] for t in val}):
            by=[t for t in val if t["year"]==y]; cy=[t for t in by if fn(t)]
            if cy and stats(cy)["expectancy_r"]<stats(by)["expectancy_r"]: worse_years+=1
        ok=bool(imp_d>=.10 and imp_v>=.10 and sv.get("n",0)>=80 and (sv.get("profit_factor") or 0)>=1.20 and worse_years<=1)
        cand_out.append({"candidate":name,"discovery":sd,"validation":sv,"improvement_discovery_r":imp_d,
          "improvement_validation_r":imp_v,"validation_years_worse":worse_years,"oos_validated":ok})
    per_year=group(rows,"year")
    result={"source":"output/walk_forward_trades.csv","n":len(rows),
      "period":[min(t['signal_date'] for t in rows),max(t['signal_date'] for t in rows)],
      "overall":stats(rows),"expectancy_cluster_bootstrap_95ci":cluster_ci(rows),
      "discovery_2022_2024":base_d,"validation_2025_2026":base_v,
      "per_year":per_year,"per_regime":group(rows,"regime"),"per_sector":group(rows,"sector"),
      "per_score":group(rows,"score_bin"),"per_risk_bin":group(rows,"risk_bin"),
      "per_exit":group(rows,"exit_reason"),"candidates":cand_out,
      "sector_coverage":dict(Counter(sectors.values())),
      "regime_coverage":dict(Counter(t['regime'] for t in rows)),
      "max_trades_one_signal_date":max(Counter(t['signal_date'] for t in rows).values()),
      "unique_tickers":len(sectors),
      "validated_candidates":[c["candidate"] for c in cand_out if c["oos_validated"]]}
    with open(os.path.join(ROOT,"output","walk_forward_learning.json"),"w") as f: json.dump(result,f,ensure_ascii=False,indent=1)
    L=["# דוח למידה — Walk-Forward (Model Ayin)","",
      f"מקור: `output/walk_forward_trades.csv` · n={len(rows)} עסקאות · {result['period'][0]} עד {result['period'][1]} · {len(sectors)} טיקרים.","",
      "## שיטה נגד Overfit","",
      "- כללי המועמדים נבחנו כרשימה סגורה וקטנה (לא חיפוש חופשי על פרמטרים).",
      "- גילוי (discovery): 2022–2024. אימות OOS שלא שימש לבחירה: 2025–2026.",
      "- הצעת שינוי כלל רק אם: שיפור תוחלת ≥0.10R בשני התקופות, n≥80 באימות, PF≥1.20 באימות, ולא גרוע מהבסיס ביותר משנת אימות אחת.",
      "- משטר שוק: SPY בסגירת יום האות מול SMA200 ותשואת 63 יום (bull/bear/mixed) — ידוע לפני כניסת next-open, בלי lookahead.",
      "- סקטור: הסקטור הנוכחי מ-Yahoo, לא point-in-time — פילוח תיאורי בלבד, לא בסיס לכלל בלי אימות נוסף.",
      "- עסקאות חופפות בין טיקרים באותם ימי שוק: n אפקטיבי קטן מה-n הנומינלי; לכן CI ב-bootstrap לפי תאריך אות.","",
      f"## תוצאה כוללת\n\nתוחלת {result['overall']['expectancy_r']:+.3f}R · Win {result['overall']['win_rate']*100:.1f}% · PF {result['overall']['profit_factor']} · סה\"כ {result['overall']['total_r']:+.1f}R · CI95 לתוחלת (cluster לפי תאריך): {result['expectancy_cluster_bootstrap_95ci']} · מקסימום עסקאות ביום אות אחד: {result['max_trades_one_signal_date']}.",
      f"\nבסיס גילוי 2022–2024: n={base_d['n']}, {base_d['expectancy_r']:+.3f}R, PF {base_d['profit_factor']}. בסיס אימות 2025–2026: n={base_v['n']}, {base_v['expectancy_r']:+.3f}R, PF {base_v['profit_factor']}."]
    L+=table("לפי שנה",per_year); L+=table("לפי משטר שוק (SPY)",result["per_regime"])
    L+=table("לפי סקטור (נוכחי, לא point-in-time)",result["per_sector"])
    L+=table("לפי ציון כניסה",result["per_score"]); L+=table("לפי רוחב סיכון (risk %)",result["per_risk_bin"])
    L+=table("לפי סיבת יציאה (תיאורי — לא ידוע בכניסה)",result["per_exit"])
    L+=["\n## מועמדי שינוי כלל — גילוי מול אימות OOS\n",
      "| מועמד | n גילוי | שיפור גילוי R | n אימות | תוחלת אימות R | PF אימות | שיפור אימות R | שנים גרועות | אומת OOS? |",
      "|---|---:|---:|---:|---:|---:|---:|---:|---|"]
    for c in cand_out:
        L.append(f"| {c['candidate']} | {c['discovery'].get('n',0)} | {c['improvement_discovery_r']:+.3f} | {c['validation'].get('n',0)} | {c['validation'].get('expectancy_r',0):+.3f} | {c['validation'].get('profit_factor')} | {c['improvement_validation_r']:+.3f} | {c['validation_years_worse']} | {'כן' if c['oos_validated'] else 'לא'} |")
    v=result["validated_candidates"]
    L+=["\n## מסקנה והצעת כללים\n",
      ("מועמדים שאומתו OOS לפי הקריטריונים שנקבעו מראש: "+", ".join(v)+". ההצעה: לאמץ רק אותם, כניסוי paper/live מבוקר, בלי שינויי פרמטרים נוספים במקביל." if v else "אף מועמד לא עבר את כל קריטריוני ה-OOS שנקבעו מראש. **אין הצעת שינוי כלל** — שינוי על בסיס הפילוחים שלמעלה בלבד יהיה overfit."),
      "","### מה לא ללמוד מהנתונים האלה","",
      "- לא לבחור/להחריג סקטור או טיקר לפי הטבלה: סקטור נוכחי, survivorship של היקום הנוכחי, וריבוי השוואות.",
      "- לא לכוונן ספי ציון/סיכון נוספים על אותן שנים — כל סף חדש דורש תקופת אימות חדשה.",
      "- שנה בודדת (כולל 2026 החלקית/עדכנית) אינה ראיה; לכן נדרשו שתי תקופות ועקביות שנתית.",
      "- תוצאות R אינן תשואת תיק: אין מגבלת חשיפה/קורלציה בין עסקאות חופפות, אין slippage מעבר לעלות הקבועה.","",
      "### קריטריון הפרכה להמשך","",
      "כל כלל שיאומץ ייבחן על עסקאות חדשות בלבד (paper/live): אחרי n≥100, אם שיפור התוחלת מול הבסיס המקביל <0.10R או PF<1.20 — מבטלים את השינוי. לא מעדכנים ספים באמצע המדגם.","",
      "נוצר על ידי `scripts/analyze_walk_forward_learning.py`; נתונים גולמיים: `output/walk_forward_learning.json`."]
    with open(os.path.join(ROOT,"output","walk_forward_learning.md"),"w") as f: f.write("\n".join(L)+"\n")
    print(json.dumps({"n":len(rows),"validated":v,"overall":result["overall"]},ensure_ascii=False))

if __name__=="__main__": main()
