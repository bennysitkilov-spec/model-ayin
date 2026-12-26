# מודל ע 2.0 — מקורות והרשאות (רמת בית השקעות)

## אמת על "גישה בלתי מוגבלת"
אין דבר כזה באופן חוקי/טכני. המודל ב-GitHub **לא** יורש את חשבונות Muse,
הדפדפן המחובר, WhatsApp או הרשאות דלה. הוא יכול להשתמש רק ב:
1. מקורות ציבוריים בלי מפתח (רשומים למטה) — עובדים מיד.
2. מפתחות API שדלה עצמו יוצר ומזין ב-GitHub Secrets — אופציונלי, משדרג כיסוי.
לעולם לא סיסמת ברוקר/בנק, לעולם לא מפתח בקוד או בצ'אט.

## 24 מקורות רשומים (`python main.py sources`)
| # | מקור | קטגוריה | גישה |
|---|---|---|---|
|1|Yahoo chart|מחיר מתואם|בלי מפתח|
|2|Stooq CSV|אימות מחיר|בלי מפתח (לעיתים חסום -> NA)|
|3|Nasdaq API|אימות מחיר|בלי מפתח (לעיתים timeout -> NA)|
|4|Yahoo quoteSummary|פונדמנטלי/Forward PE|בלי מפתח (לעיתים חסום -> NA)|
|5|SEC EDGAR submissions|8-K/10-Q/10-K|בלי מפתח, רשמי|
|6|SEC XBRL companyconcept|הכנסות/רווח/נכסים רשמיים|בלי מפתח|
|7|SEC Form 4|אינסיידרים (תאריך+קישור)|בלי מפתח|
|8|FINRA short interest|שורט דו-שבועי|בלי מפתח, פיגור ~10 יום|
|9|FINRA short volume|נפח שורט יומי (לא פוזיציות)|בלי מפתח|
|10|iBorrowDesk|borrow|ידני/בתשלום לאוטומטי|
|11|Yahoo options|IV/Put-Call/MaxPain (חישוב)|בלי מפתח, מושהה|
|12|CBOE VIX|תנודתיות מאקרו|בלי מפתח (לעיתים 403 -> NA; גיבוי ^VIX ב-Yahoo)|
|13|FRED CSV|DGS10/DGS2/אבטלה|בלי מפתח (לעיתים timeout -> NA; גיבוי ^TNX)|
|14|Treasury FiscalData|ריביות ממשל|בלי מפתח|
|15|BLS API|CPI|בלי מפתח|
|16|Yahoo RSS|חדשות|בלי מפתח|
|17|Google News RSS|חדשות אימות שני|בלי מפתח|
|18|StockTwits API|רגש קמעונאי|בלי מפתח, התראת צפיפות בלבד|
|19|Reddit JSON|רגש|בלי מפתח (לעיתים 403 -> NA)|
|20|TradingView|טכני קהילה|קישור בלבד, אין API ציבורי חינמי לגיטימי|
|21|X|רגש|קישור בלבד, API בתשלום|
|22|Finnhub|ציטוט/חדשות חשבון|מפתח `FINNHUB_API_KEY`|
|23|Alpha Vantage|סקירה/יעד אנליסטים|מפתח `ALPHAVANTAGE_API_KEY`|
|24|FMP|ציטוט/PE/EPS|מפתח `FMP_API_KEY`|

בנוסף הקשר שוק חי מ-Yahoo: SPY/QQQ/IWM/^VIX/^TNX/DXY/נפט/זהב/BTC,
וסקטורים RS מול SPY. אותו נתון משני אגרגטורים לא נספר כשתי ראיות.

## הפעלת מפתחות (אופציונלי, דלה בלבד)
GitHub repo -> Settings -> Secrets and variables -> Actions -> New repository secret:
`FINNHUB_API_KEY`, `ALPHAVANTAGE_API_KEY`, `FMP_API_KEY`, `SEC_USER_AGENT` (שם+מייל).
בלי מפתח: `NA_NO_KEY` גלוי, המערכת רצה על החינמי. מפתח לא נכנס לקוד/לדוח.

## פקודות
    python main.py sources
    python main.py dossier --ticker HII --portfolio-value 386623 --out output
    python main.py daily --universe data/universe.txt --top 30 --out output

תיק מניה = פסק, ציונים נפרדים, שערי P0-P3, טכני עמוק (מבנה/תבניות/נרות/
MACD/Stochastic/Bollinger/פיבוטים/תמיכה-התנגדות), דובי, בטא/קורלציה,
גודל פוזיציה כחישוב בלבד, Kill Switch, וטבלת ראיות: סטטוס+קישור+שעה לכל מקור.
חוסר גלוי מוריד ביטחון, לא מושמט. אישור/ביטול בסגירה רשמית בלבד.
לא ייעוץ השקעות, לא בוצעה עסקה.
