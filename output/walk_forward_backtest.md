# Walk-forward backtest — Model Ayin

נוצר: 2027-01-01T15:17:49+00:00 · שנות מבחן (out-of-sample): 2022-2026 · חלון train/context: 3 שנים לפני כל שנת מבחן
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
| Model Ayin, עלויות x1 | 5230 | +0.085R | +442.9R | 44.4% | 1.165 | 134.5R |
| Model Ayin, עלויות x2 | 5230 | +0.044R | +227.9R | 43.8% | 1.081 | 192.5R |
| Model Ayin, עלויות x3 | 5230 | +0.002R | +12.8R | 43.0% | 1.004 | 250.6R |
| Baseline: breakout בלבד, עלויות x1 | 10977 | +0.055R | +607.6R | 43.4% | 1.103 | 323.1R |
| Baseline: breakout בלבד, עלויות x2 | 10977 | +0.013R | +147.3R | 42.9% | 1.024 | 364.0R |
| Baseline: breakout בלבד, עלויות x3 | 10977 | -0.029R | -313.0R | 42.2% | 0.951 | 486.7R |

Baseline buy-and-hold מצטבר 2022-2026: SPY +62.8% · universe equal-weight +115.3%

## לפי שנת מבחן (fold)

### 2022 (train/context 2019-2021)

| אסטרטגיה | n | Expectancy | Total | Win rate | Profit factor | Max DD (R) |
|---|---:|---:|---:|---:|---:|---:|
| Train/context, עלויות x1 | 2973 | +0.060R | +179.6R | 45.0% | 1.114 | 132.8R |
| Model Ayin, עלויות x1 | 618 | -0.112R | -69.2R | 38.2% | 0.798 | 99.1R |
| Model Ayin, עלויות x2 | 618 | -0.149R | -92.4R | 37.5% | 0.742 | 113.1R |
| Model Ayin, עלויות x3 | 618 | -0.187R | -115.7R | 36.7% | 0.69 | 129.5R |
| Baseline: breakout בלבד, עלויות x1 | 1548 | -0.066R | -101.3R | 39.7% | 0.885 | 323.1R |

Buy-and-hold 2022: SPY -18.2% (max DD 24.5%) · universe EW -12.4% (max DD 23.3%)

### 2023 (train/context 2020-2022)

| אסטרטגיה | n | Expectancy | Total | Win rate | Profit factor | Max DD (R) |
|---|---:|---:|---:|---:|---:|---:|
| Train/context, עלויות x1 | 2583 | +0.001R | +2.6R | 42.1% | 1.002 | 132.8R |
| Model Ayin, עלויות x1 | 1198 | +0.110R | +131.4R | 44.2% | 1.215 | 116.5R |
| Model Ayin, עלויות x2 | 1198 | +0.067R | +79.7R | 43.5% | 1.124 | 131.4R |
| Model Ayin, עלויות x3 | 1198 | +0.023R | +28.0R | 42.9% | 1.042 | 163.9R |
| Baseline: breakout בלבד, עלויות x1 | 2307 | +0.169R | +389.9R | 46.9% | 1.342 | 188.8R |

Buy-and-hold 2023: SPY +26.2% (max DD 10.0%) · universe EW +30.4% (max DD 15.1%)

### 2024 (train/context 2021-2023)

| אסטרטגיה | n | Expectancy | Total | Win rate | Profit factor | Max DD (R) |
|---|---:|---:|---:|---:|---:|---:|
| Train/context, עלויות x1 | 2743 | +0.051R | +139.6R | 43.3% | 1.096 | 145.6R |
| Model Ayin, עלויות x1 | 1286 | +0.202R | +260.2R | 48.8% | 1.423 | 47.1R |
| Model Ayin, עלויות x2 | 1286 | +0.158R | +203.2R | 48.3% | 1.316 | 51.3R |
| Model Ayin, עלויות x3 | 1286 | +0.114R | +146.3R | 47.7% | 1.217 | 57.5R |
| Baseline: breakout בלבד, עלויות x1 | 2468 | +0.071R | +174.3R | 44.0% | 1.131 | 148.7R |

Buy-and-hold 2024: SPY +24.9% (max DD 8.4%) · universe EW +24.0% (max DD 9.0%)

### 2025 (train/context 2022-2024)

| אסטרטגיה | n | Expectancy | Total | Win rate | Profit factor | Max DD (R) |
|---|---:|---:|---:|---:|---:|---:|
| Train/context, עלויות x1 | 3091 | +0.103R | +318.2R | 44.8% | 1.203 | 134.5R |
| Model Ayin, עלויות x1 | 1065 | +0.059R | +62.4R | 44.2% | 1.112 | 100.3R |
| Model Ayin, עלויות x2 | 1065 | +0.018R | +18.7R | 43.2% | 1.032 | 111.9R |
| Model Ayin, עלויות x3 | 1065 | -0.023R | -24.9R | 42.1% | 0.959 | 123.6R |
| Baseline: breakout בלבד, עלויות x1 | 2382 | +0.017R | +40.2R | 42.5% | 1.031 | 193.7R |

Buy-and-hold 2025: SPY +17.7% (max DD 18.8%) · universe EW +25.5% (max DD 22.0%)

### 2026 (train/context 2023-2025)

| אסטרטגיה | n | Expectancy | Total | Win rate | Profit factor | Max DD (R) |
|---|---:|---:|---:|---:|---:|---:|
| Train/context, עלויות x1 | 3496 | +0.121R | +422.6R | 45.5% | 1.238 | 128.5R |
| Model Ayin, עלויות x1 | 1063 | +0.055R | +58.1R | 43.2% | 1.104 | 56.4R |
| Model Ayin, עלויות x2 | 1063 | +0.018R | +18.6R | 43.0% | 1.032 | 64.0R |
| Model Ayin, עלויות x3 | 1063 | -0.020R | -20.9R | 42.2% | 0.965 | 79.3R |
| Baseline: breakout בלבד, עלויות x1 | 2272 | +0.046R | +104.6R | 42.7% | 1.085 | 111.5R |

Buy-and-hold 2026: SPY +7.3% (max DD 11.6%) · universe EW +21.0% (max DD 9.7%)

טיקרים שלא נטענו: 12 (AGLT, DPC, HAWK, HONA, INFQ, INIO, LFTO, MBGL, MMED, SUNB, VRNS, VYLR)
