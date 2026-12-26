# העלאה למאגר הפרטי bennysitkilov-spec/model-ayin (להורה/דפדפן)
הבעיה הקודמת: במאגר יש zip + workflow ישן שמריץ bedikat_ayin.py create DAILY, לא את הסורק.
1. לחלץ את model-ayin-full.zip ולהעלות את התוכן לשורש המאגר (לא zip בתוך zip):
   main.py, ayin/, data/universe.txt, journal/, tests/, README.md, .gitignore,
   .github/workflows/model-ayin-daily.yml (מחליף את ה-workflow הישן).
2. אופציונלי: Settings > Secrets and variables > Actions > FINNHUB_API_KEY (מפתח חשבון Finnhub של דלה).
   בלי זה רץ על Yahoo+SEC חינמי. לא להדביק מפתח בצ'אט/בקוד.
3. Actions > Model Ayin Daily > Run workflow. לאמת: טסטים עוברים, artifact עם report.md/scan.json/
   sectors.json/shadow.json, ו-commit daily עם journal/ + output/report.md.
4. סריקת 626 מניות עשויה לקחת זמן רב בגלל מגבלות Yahoo; timeout 120 דקות ו-cache מוגדרים.
