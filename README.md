# מודל ע 1.1 — מערכת חיה
סורק פריצות, תמחור זול, סקטורים, חדשות, יומן החלטות, Shadow Portfolio ובקטסט.
Muse מנהל, ChatGPT+Claude ביקורת עיוורת. אין כניסה בלי יציאה כתובה. לא ייעוץ השקעות.

## הרצה (Python 3.12, בלי תלויות ובלי מפתחות)
    python main.py scan --tickers HII,INTU,LHX --record
    python main.py scan --universe data/universe.txt --top 20 --record
    python main.py sectors
    python main.py backtest --tickers AAPL,MSFT,NVDA
    python main.py shadow-update
    python tests/test_ayin.py

## כללים
- ציוני Value/Breakout/News נפרדים, בלי ממוצע יחיד. שערי P0-P3, AND קשיח.
- פריצה: סגירה מעל שיא 20 יום +0.5%, מחזור ≥1.5x, מעל SMA20>SMA50, RSI 55-75, ציון ≥80.
- סיכון R=max(2*ATR,2%), דחייה מעל 8%, יעד 2R, הצלחה +2R לפני -1R ב-20 יום.
- חדשות RSS עם חותמת זמן, ציון 0-3, בדיקת priced-in. נתון חסר = NA_NO_SOURCE, לא מומצא.
- כל איתות נרשם ביומן וב-Shadow גם אם לא בוצע. תוצאות 5/20/60 יום עם עלויות.
- בקטסט walk-forward 60/20/20, כניסה פתיחה הבאה, סטופ קודם ביום דו-משמעי, בלי lookahead.
- הפרכה: רכיב נדחה אם שיפור תוחלת במבחן <0.10R או n<200 לזרוע.

## מגבלות ידועות
- Forward PE מ-Yahoo עלול להיחסם -> מסומן NA, ציון ערך הוא פרוקסי מחיר בלבד.
- יקום נוכחי = survivorship bias בבקטסט. מחירי Yahoo מתואמי ספליט/דיבידנד.
- יום מסחר מקוצר מעוות יחס מחזור. אישור/ביטול רק בסגירה רשמית.

## מערכת מלאה — API אמיתי וחיבור חשבון
- פקודה אחת: `python main.py daily --universe data/universe.txt --top 30 --out output`
  מריצה סקטורים + סריקת 626 מניות (שני שלבים) + העשרת מועמדות + Shadow + דוח עברית `output/report.md`.
- מקורות חיים בלי מפתח: Yahoo chart (מחירים מתואמים), Yahoo RSS (חדשות), SEC EDGAR רשמי (8-K/10-Q/10-K/Form 4 עם קישורים).
- API חשבון אופציונלי: Finnhub. ב-GitHub: Settings > Secrets and variables > Actions > New repository secret,
  שם `FINNHUB_API_KEY`, ערך המפתח מהחשבון. בלי מפתח מסומן NA_NO_KEY והמערכת רצה על המקורות החינמיים.
  אופציונלי גם `SEC_USER_AGENT` עם שם ומייל ל-EDGAR. מפתחות לעולם לא נכנסים לקוד/למאגר.
- GitHub Actions: שלישי-שבת 08:00 Asia/Jerusalem, טסטים, daily, artifact 30 יום, commit יומן+דוח חזרה למאגר.

## מודל ע 2.0 — מקצועי, 24 מקורות
ראה `SOURCES.md`. פקודות חדשות:
    python main.py sources
    python main.py dossier --ticker HII --portfolio-value 386623 --out output
מקורות: Yahoo/SEC EDGAR+XBRL+Form4/FINRA שורט/אופציות/חדשות כפולות/
StockTwits/מאקרו FRED-Treasury-BLS-CBOE/הקשר שוק, ועוד.
TradingView/X קישור בלבד (אין API חינמי לגיטימי), borrow ידני,
Finnhub/AlphaVantage/FMP רק עם מפתח דלה ב-GitHub Secrets.
המודל לא יורש הרשאות Muse/דפדפן; אין "גישה בלתי מוגבלת".
