# Model Ayin — ביקורת שלבים 0–1 (2027-01-01)

## שלב 0 — הקפאת snapshot
- מאגר: `bennysitkilov-spec/model-ayin`, ענף `main`.
- SHA מוקפא: `9bfa42d96096256426f9f1e262e6efa9e43a987f` ("Install requests in verify workflow").
- כל הממצאים להלן נקראו מהקוד ב-SHA זה. לא בוצע שינוי קוד; commit זה מוסיף דוח זה בלבד, ולכן ה-HEAD יזוז — ה-snapshot הוא ה-parent.
- לא הורץ סריקה חיה; ספירות ריצה אינן מאומתות כאן.

## שלב 1 — מפת זרימת החלטות
`main.py` (daily/scan) → `ayin/scanner.py: scan()` → `data.fetch_bars` לכל טיקר → `analyze()` → מיון → `api_sources.enrich_candidates` → דוח/הצגה.

1. `analyze()`: breakout (מגמה, RSI, נפח, בסיס, מרחק מ-SMA50), value (forward PE, drawdown52w, מרחק מ-SMA200), news (0–3, priced_in). אין ציון מאוחד — AND gates.
2. תוכנית סיכון: `R=max(2*ATR, 2% entry)`, נדחית אם `risk/price>8%` (P3); יעד +2R, אופק 20 ימי מסחר.
3. Verdict: `BREAKOUT_CANDIDATE` אם breakout>=80 + plan + לא priced_in; `CHEAP_WATCH` אם value>=60 ו-breakout>=40 + plan; `WATCH` אם breakout>=55 + plan; אחרת `NO_SIGNAL`.
4. אחרי ה-verdict: quality/history/kill יכולים רק לחסום BREAKOUT_CANDIDATE (history אינו חוסם, ראו להלן).
5. `scan()`: שגיאת טיקר נרשמת כ-`errors` וממשיכים; מיון לפי `(breakout, value)` יורד; `sector_rank` נקבע לפני העשרת API; העשרה רק ל-`enrich_top` הראשונים.

## ספירות (counts)
- יקום מוצהר: 626 טיקרים (`MODEL-AYIN.md`, `ayin/config.py` — SECTORS; נטען גם מ-`data/tickers.json`).
- `output/backtest.json`: `universe: 626`, `fetched: 614` — פער 12 שלא נשלפו באותה ריצה; אינו אימות חי.
- סקטורים ב-`config.py`: 11 רשימות (Technology, Semiconductors, Software, Health, Finance, Consumer, Energy, Industrials, Materials, Utilities, RealEstate) + `WATCHLIST` נפרד. חפיפה/כפילויות אפשריות בין רשימות (Technology/Semiconductors/Software) — לא נספרו ייחודיים בביקורת זו.
- `scan()` מחזיר את כל התוצאות שנותחו (לא רק TopN); החיתוך ל-TopN קורה בהעשרה ובהצגה.

## הטיית TopN — ממצא מרכזי
- `scanner.scan(enrich_top=30)` כברירת מחדל: רק 30 הראשונים במיון `(breakout,value)` מקבלים העשרת API. מי שמתחת לחתך לא יכול לעלות בעקבות מידע API — הטיית בחירה מובנית, וגם `sector_rank` קפוא לפני ההעשרה.
- `main.py`: `daily --top` ברירת מחדל 30, `scan --top` ברירת מחדל 20 — אך `--top` אינו מועבר ל-`scan(enrich_top=...)`; הוא משפיע רק על תצוגה/דוח. שינוי `--top` לא משנה את עומק ההעשרה (תמיד 30).
- בתוך ההעשרה: `api_sources.enrich_candidates(candidates, top=5)` כברירת מחדל — אם נקרא בלי `top`, רק 5 הראשונים מועשרים בפועל. יש לוודא מה ה-caller מעביר (פער 30 מול 5).
- מסקנה: מדידת איכות TopN חייבת לציין enrich_top, top תצוגה וסדר מיון — אחרת אינה ניתנת לשחזור.

## השפעת API
- `ayin/api_sources.py: enrich_candidates` מוסיף `api_sources` למועמדים העליונים בלבד.
- ההעשרה אינה משנה `scores`, `verdict` או סדר מיון ב-`scanner.py` — תוספת מידע לתצוגה/dossier, לא גורם החלטה. השפעתה על הבחירה אפסית כיום; ההטיה היא מי מקבל מידע נוסף (TopN) ומי לא.
- ב-`ayin/dossier.py` מחירי מקורות משמשים ל-`risk.kill_switch(prices)` — שם פער מחירים בין מקורות כן יכול לחסום.
- מידע API חסר/שגוי אינו גורם חוסם ב-scanner; NA נשאר שקט בהחלטה.

## שילוב quality / history / risk
- Quality (`ayin/quality_gates.py: liquidity_gate` ב-`analyze`): סיבות חוסמות (לא NA) הופכות `BREAKOUT_CANDIDATE` ל-`BLOCKED_QUALITY`. NA מסומן (`blocking_reasons` מסנן `NA:`) אך אינו חוסם — "NA spread is flagged, not silent", אך עדיין עובר.
- History (`ayin/history_agent.py: history_agent(bars)`): מחושב לכל טיקר, נשמר ב-`r["history"]`, שגיאה `NA_ERROR`. אינו משפיע על verdict/ציון/מיון — מידע בלבד.
- Risk (`ayin/risk.py: kill_switch` ב-`analyze`): מקבל `[price]` יחיד + `AYIN_PORTFOLIO_DRAWDOWN_PCT`; `AYIN_KILL_SWITCH=1` חוסם ידנית. `entries_allowed=False` הופך `BREAKOUT_CANDIDATE` ל-`BLOCKED_KILL_SWITCH`. עם מחיר יחיד אין בדיקת פער מקורות ב-scanner (בניגוד ל-dossier), ו-drawdown תלוי במשתנה סביבה — ברירת המחדל לאפשר.
- סדר: quality לפני kill; שניהם חלים רק על BREAKOUT_CANDIDATE, לא על CHEAP_WATCH/WATCH.

## פערים לשלבים הבאים (לא בוצעו)
1. לחבר `--top` ל-`enrich_top` ולהבהיר 30 מול 5.
2. להחליט אם history/API נכנסים לציון או נשארים מידע — ולתעד.
3. מדיניות NA אחידה ב-quality וב-API: חוסם או מסומן בלבד.
4. ספירת טיקרים ייחודיים ללא כפילות; אימות חי של 626/614.
5. kill_switch ב-scanner עם מקור מחיר שני, כמו ב-dossier.
