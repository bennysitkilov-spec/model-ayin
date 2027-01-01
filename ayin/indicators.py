"""Pure-python indicators. All functions take bars oldest-first, use only past data."""
import math

def closes(bars): return [b["close"] for b in bars]
def sma(vals, n):
    return sum(vals[-n:]) / n if len(vals) >= n else None
def ema(vals, n):
    if len(vals) < n: return None
    k = 2 / (n + 1); e = sum(vals[:n]) / n
    for v in vals[n:]: e = v * k + e * (1 - k)
    return e
def ret(vals, n):
    return vals[-1] / vals[-1 - n] - 1 if len(vals) > n and vals[-1 - n] else None
def dollar_volume(bars, n=20):
    s = bars[-n:]
    return sum(b["close"] * b["volume"] for b in s) / len(s) if s else None
def volume_ratio(bars, n=20):
    if len(bars) < n + 1: return None
    avg = sum(b["volume"] for b in bars[-n - 1:-1]) / n
    return bars[-1]["volume"] / avg if avg else None
def base_volume_ratio(bars):
    """Volume dry-up in base: last 10d avg / prior 30d avg. Hypothesis SH_BASE_VOL_RATIO<=0.70."""
    if len(bars) < 40: return None
    recent = sum(b["volume"] for b in bars[-10:]) / 10
    prior = sum(b["volume"] for b in bars[-40:-10]) / 30
    return recent / prior if prior else None
def prior_high(bars, n=20):
    return max(b["high"] for b in bars[-n - 1:-1]) if len(bars) > n else None
def drawdown_52w(bars):
    hi = max(b["high"] for b in bars[-252:])
    return bars[-1]["close"] / hi - 1 if hi else None
def rsi(vals, n=14):
    """Wilder RSI. Flat series -> 50 (not 100); all gains -> 100, all losses -> 0."""
    if len(vals) < n + 1: return None
    gains = losses = 0.0
    for i in range(1, n + 1):
        d = vals[i] - vals[i - 1]
        gains += max(d, 0); losses += max(-d, 0)
    avg_gain, avg_loss = gains / n, losses / n
    for i in range(n + 1, len(vals)):
        d = vals[i] - vals[i - 1]
        avg_gain = (avg_gain * (n - 1) + max(d, 0)) / n
        avg_loss = (avg_loss * (n - 1) + max(-d, 0)) / n
    if avg_loss == 0:
        return 50.0 if avg_gain == 0 else 100.0
    if avg_gain == 0:
        return 0.0
    return 100 - 100 / (1 + avg_gain / avg_loss)
def atr(bars, n=14):
    """Wilder ATR (smoothed true range), not a simple mean of the last n TRs."""
    if len(bars) < n + 1: return None
    def tr(i):
        b, p = bars[i], bars[i - 1]
        return max(b["high"] - b["low"], abs(b["high"] - p["close"]), abs(b["low"] - p["close"]))
    value = sum(tr(i) for i in range(1, n + 1)) / n
    for i in range(n + 1, len(bars)):
        value = (value * (n - 1) + tr(i)) / n
    return value
