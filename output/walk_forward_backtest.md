# Walk-forward backtest — Model Ayin

נוצר: 2027-01-02T10:58:05+00:00 · שנות מבחן (out-of-sample): 2022-2026 · חלון train/context: 3 שנים לפני כל שנת מבחן
Universe: 614/626 טיקרים נטענו (98.1%) · עלות בסיס: 0.10% לצד · אופק: 20 ימי מסחר

## מתודולוגיה (ללא lookahead)
- הסיגנל בסגירת יום t משתמש רק ב-bars[:t+1] (`ayin.backtest.signal_at`, ציון >= 80, כלל קבוע — שום פרמטר לא כוונן על שנת המבחן).
- כניסה בפתיחת היום הבא; סטופ נבדק לפני יעד ביום דו-משמעי (stop-first); cooldown לכל טיקר עד יציאת העסקה הקודמת.
- עסקאות train שיוצאות בתוך שנת המבחן נמחקו (purge) כדי שסטטיסטיקת ה-train לא תשתמש בתוצאות מתקופת המבחן.
- עלויות x1/x2/x3 = מכפלות של 0.10% לצד (כניסה+יציאה), מומרות ל-R לפי מרחק הסטופ.
- Max drawdown ב-R הוא drawdown של רצף העסקאות (עסקאות חופפות בין טיקרים), לא drawdown של תיק.
- מגבלות: survivorship (universe נוכחי על שנים קודמות), מחירי Yahoo מותאמים, gap מעבר לסטופ ממולא בסטופ (כמו ב-`ayin/backtest.py`), אין slippage מעבר למכפלת העלות.

## תוצאה מצטברת out-of-sample

| אסטרטגיה | n | Expectancy | Total | Win rate | Profit factor | Max DD (R) |
|---|---:|---:|---:|---:|---:|---:|
| Model Ayin, עלויות x1 | 5757 | +0.059R | +341.5R | 43.9% | 1.109 | 182.0R |
| Model Ayin, עלויות x2 | 5757 | +0.019R | +108.3R | 43.2% | 1.033 | 245.7R |
| Model Ayin, עלויות x3 | 5757 | -0.022R | -125.0R | 42.5% | 0.963 | 309.4R |
| Baseline: breakout בלבד, עלויות x1 | 10688 | +0.047R | +500.7R | 43.9% | 1.084 | 315.4R |
| Baseline: breakout בלבד, עלויות x2 | 10688 | +0.006R | +61.1R | 43.3% | 1.01 | 394.5R |
| Baseline: breakout בלבד, עלויות x3 | 10688 | -0.035R | -378.5R | 42.6% | 0.941 | 558.9R |

Baseline buy-and-hold מצטבר 2022-2026: SPY +62.8% · universe equal-weight +115.2%

## לפי שנת מבחן (fold)

### 2022 (train/context 2019-2021)

| אסטרטגיה | n | Expectancy | Total | Win rate | Profit factor | Max DD (R) |
|---|---:|---:|---:|---:|---:|---:|
| Train/context, עלויות x1 | 3327 | +0.061R | +202.5R | 46.1% | 1.113 | 168.0R |
| Model Ayin, עלויות x1 | 695 | -0.141R | -98.0R | 38.6% | 0.756 | 129.4R |
| Model Ayin, עלויות x2 | 695 | -0.178R | -123.8R | 37.5% | 0.704 | 144.8R |
| Model Ayin, עלויות x3 | 695 | -0.215R | -149.6R | 37.0% | 0.656 | 162.9R |
| Baseline: breakout בלבד, עלויות x1 | 1497 | -0.086R | -128.2R | 40.0% | 0.855 | 315.4R |

Buy-and-hold 2022: SPY -18.2% (max DD 24.5%) · universe EW -12.4% (max DD 23.3%)

### 2023 (train/context 2020-2022)

| אסטרטגיה | n | Expectancy | Total | Win rate | Profit factor | Max DD (R) |
|---|---:|---:|---:|---:|---:|---:|
| Train/context, עלויות x1 | 2854 | -0.009R | -24.3R | 42.8% | 0.985 | 168.0R |
| Model Ayin, עלויות x1 | 1329 | +0.114R | +151.8R | 44.7% | 1.217 | 134.8R |
| Model Ayin, עלויות x2 | 1329 | +0.072R | +96.1R | 43.9% | 1.132 | 148.7R |
| Model Ayin, עלויות x3 | 1329 | +0.030R | +40.5R | 43.1% | 1.053 | 181.9R |
| Baseline: breakout בלבד, עלויות x1 | 2279 | +0.161R | +367.8R | 47.7% | 1.317 | 195.4R |

Buy-and-hold 2023: SPY +26.2% (max DD 10.0%) · universe EW +30.4% (max DD 15.1%)

### 2024 (train/context 2021-2023)

| אסטרטגיה | n | Expectancy | Total | Win rate | Profit factor | Max DD (R) |
|---|---:|---:|---:|---:|---:|---:|
| Train/context, עלויות x1 | 3087 | +0.046R | +142.7R | 44.1% | 1.085 | 209.3R |
| Model Ayin, עלויות x1 | 1379 | +0.186R | +256.5R | 47.8% | 1.362 | 57.4R |
| Model Ayin, עלויות x2 | 1379 | +0.142R | +195.7R | 47.3% | 1.264 | 59.9R |
| Model Ayin, עלויות x3 | 1379 | +0.098R | +135.0R | 46.7% | 1.175 | 69.8R |
| Baseline: breakout בלבד, עלויות x1 | 2465 | +0.074R | +182.0R | 43.9% | 1.132 | 147.2R |

Buy-and-hold 2024: SPY +24.9% (max DD 8.4%) · universe EW +24.0% (max DD 9.0%)

### 2025 (train/context 2022-2024)

| אסטרטגיה | n | Expectancy | Total | Win rate | Profit factor | Max DD (R) |
|---|---:|---:|---:|---:|---:|---:|
| Train/context, עלויות x1 | 3391 | +0.091R | +310.3R | 44.7% | 1.172 | 182.0R |
| Model Ayin, עלויות x1 | 1229 | -0.008R | -9.5R | 43.1% | 0.986 | 128.3R |
| Model Ayin, עלויות x2 | 1229 | -0.048R | -58.7R | 42.0% | 0.919 | 142.1R |
| Model Ayin, עלויות x3 | 1229 | -0.088R | -107.9R | 40.8% | 0.856 | 167.5R |
| Baseline: breakout בלבד, עלויות x1 | 2287 | -0.025R | -57.3R | 42.7% | 0.956 | 227.4R |

Buy-and-hold 2025: SPY +17.7% (max DD 18.8%) · universe EW +25.5% (max DD 22.0%)

### 2026 (train/context 2023-2025)

| אסטרטגיה | n | Expectancy | Total | Win rate | Profit factor | Max DD (R) |
|---|---:|---:|---:|---:|---:|---:|
| Train/context, עלויות x1 | 3864 | +0.093R | +361.1R | 44.9% | 1.173 | 162.7R |
| Model Ayin, עלויות x1 | 1125 | +0.036R | +40.8R | 42.4% | 1.063 | 78.9R |
| Model Ayin, עלויות x2 | 1125 | -0.001R | -1.1R | 42.1% | 0.998 | 96.2R |
| Model Ayin, עלויות x3 | 1125 | -0.038R | -42.9R | 41.7% | 0.938 | 126.1R |
| Baseline: breakout בלבד, עלויות x1 | 2160 | +0.063R | +136.4R | 43.8% | 1.111 | 96.2R |

Buy-and-hold 2026: SPY +7.3% (max DD 11.6%) · universe EW +21.0% (max DD 9.7%)

טיקרים שלא נטענו: 12 (AGLT, DPC, HAWK, HONA, INFQ, INIO, LFTO, MBGL, MMED, SUNB, VRNS, VYLR)
