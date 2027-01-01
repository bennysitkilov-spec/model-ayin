"""Deep technicals: structure, patterns, candles, momentum, Wyckoff proxies.
All computed from bars (oldest first), past data only. Pattern labels are
labelled heuristics/proxies, not proof; confirmation/invalidation is by
official close only."""
import math
from . import indicators as ind

def macd(vals, fast=12, slow=26, signal=9):
    if len(vals) < slow + signal:
        return None
    def ema_series(v, n):
        k = 2 / (n + 1); e = sum(v[:n]) / n; out = [None] * (n - 1) + [e]
        for x in v[n:]:
            e = x * k + e * (1 - k); out.append(e)
        return out
    ef, es = ema_series(vals, fast), ema_series(vals, slow)
    line = [None if a is None or b is None else a - b for a, b in zip(ef, es)]
    valid = [x for x in line if x is not None]
    sig = ema_series(valid, signal)
    hist = valid[-1] - sig[-1] if sig and sig[-1] is not None else None
    return {"macd": round(valid[-1], 3), "signal": round(sig[-1], 3) if sig[-1] is not None else None,
            "hist": round(hist, 3) if hist is not None else None,
            "hist_prev": round(valid[-2] - sig[-2], 3) if len(valid) > 1 and sig[-2] is not None else None}

def stochastic(bars, n=14):
    if len(bars) < n:
        return None
    seg = bars[-n:]
    hi, lo = max(b["high"] for b in seg), min(b["low"] for b in seg)
    return round(100 * (bars[-1]["close"] - lo) / (hi - lo), 1) if hi > lo else None

def bollinger(vals, n=20, k=2):
    if len(vals) < n:
        return None
    seg = vals[-n:]; m = sum(seg) / n
    sd = math.sqrt(sum((x - m) ** 2 for x in seg) / n)
    return {"mid": round(m, 2), "upper": round(m + k * sd, 2), "lower": round(m - k * sd, 2),
            "width_pct": round(100 * 2 * k * sd / m, 2) if m else None,
            "pct_b": round((vals[-1] - (m - k * sd)) / (2 * k * sd), 2) if sd else None}

def pivots(bars):
    b = bars[-2] if len(bars) > 1 else bars[-1]
    p = (b["high"] + b["low"] + b["close"]) / 3
    return {"pivot": round(p, 2), "r1": round(2 * p - b["low"], 2),
            "s1": round(2 * p - b["high"], 2),
            "r2": round(p + (b["high"] - b["low"]), 2),
            "s2": round(p - (b["high"] - b["low"]), 2)}

def swings(bars, lookback=60, wing=3):
    seg = bars[-lookback:]
    highs, lows = [], []
    for i in range(wing, len(seg) - wing):
        if seg[i]["high"] == max(b["high"] for b in seg[i-wing:i+wing+1]):
            highs.append((seg[i]["date"], round(seg[i]["high"], 2)))
        if seg[i]["low"] == min(b["low"] for b in seg[i-wing:i+wing+1]):
            lows.append((seg[i]["date"], round(seg[i]["low"], 2)))
    return highs[-4:], lows[-4:]

def structure(bars):
    highs, lows = swings(bars)
    label = "range/undetermined"
    if len(highs) >= 2 and len(lows) >= 2:
        hh, hl = highs[-1][1] > highs[-2][1], lows[-1][1] > lows[-2][1]
        lh, ll = highs[-1][1] < highs[-2][1], lows[-1][1] < lows[-2][1]
        label = ("uptrend HH+HL" if hh and hl else
                 "downtrend LH+LL" if lh and ll else
                 "higher lows, no HH (base attempt)" if hl and not hh else
                 "lower highs, no LL (distribution risk)" if lh and not ll else "mixed")
    return {"label": label, "swing_highs": highs, "swing_lows": lows}

def patterns(bars):
    """Heuristic pattern proxies with explicit tolerance; labelled as such."""
    out = []
    c = ind.closes(bars); price = c[-1]
    highs, lows = swings(bars, 90)
    if len(lows) >= 2:
        (d1, l1), (d2, l2) = lows[-2], lows[-1]
        if abs(l1 - l2) / max(l1, l2) < 0.03 and price > min(l1, l2) * 1.03:
            out.append({"pattern": "double_bottom_proxy", "lows": [l1, l2],
                        "note": "heuristic; confirmation = close above neckline/swing high"})
    if len(highs) >= 2:
        (d1, h1), (d2, h2) = highs[-2], highs[-1]
        if abs(h1 - h2) / max(h1, h2) < 0.03 and price < max(h1, h2) * 0.97:
            out.append({"pattern": "double_top_proxy", "highs": [h1, h2],
                        "note": "heuristic; invalidation = close above highs"})
    ph20, ph60 = ind.prior_high(bars, 20), ind.prior_high(bars, 60)
    vr = ind.volume_ratio(bars)
    if ph20 and price > ph20 * 1.005:
        out.append({"pattern": "breakout_20d", "level": round(ph20, 2),
                    "volume_ratio": round(vr, 2) if vr else None})
    if ph60 and price > ph60 * 1.005:
        out.append({"pattern": "breakout_60d", "level": round(ph60, 2)})
    sma50 = ind.sma(c, 50); sma200 = ind.sma(c, 200)
    if sma50 and sma200:
        prev50, prev200 = ind.sma(c[:-5], 50), ind.sma(c[:-5], 200)
        if prev50 and prev200 and prev50 <= prev200 and sma50 > sma200:
            out.append({"pattern": "golden_cross_recent_5d"})
        if prev50 and prev200 and prev50 >= prev200 and sma50 < sma200:
            out.append({"pattern": "death_cross_recent_5d"})
    # Wyckoff spring proxy: undercut prior 20d low intraday, close back above it
    if len(bars) > 21:
        prior_low = min(b["low"] for b in bars[-21:-1])
        last = bars[-1]
        if last["low"] < prior_low and last["close"] > prior_low:
            out.append({"pattern": "wyckoff_spring_proxy", "prior_low": round(prior_low, 2),
                        "note": "proxy only; needs follow-through close + volume"})
        # capitulation volume: down day, volume >=2.5x, close off the low
        if vr and vr >= 2.5 and last["close"] < bars[-2]["close"]:
            rng = last["high"] - last["low"]
            if rng and (last["close"] - last["low"]) / rng > 0.4:
                out.append({"pattern": "capitulation_volume_proxy", "volume_ratio": round(vr, 2)})
    # RSI divergence proxy: price lower low vs RSI higher (20d windows)
    if len(c) > 45:
        r_now, r_then = ind.rsi(c), ind.rsi(c[:-20])
        if r_now and r_then and min(c[-20:]) < min(c[-40:-20]) and r_now > r_then + 3:
            out.append({"pattern": "rsi_bullish_divergence_proxy",
                        "rsi_now": round(r_now, 1), "rsi_20d_ago": round(r_then, 1)})
    return out

def candle(bars):
    b = bars[-1]; rng = b["high"] - b["low"]
    if not rng:
        return {"label": "no_range"}
    body = abs(b["close"] - b["open"]) / rng
    upper = (b["high"] - max(b["close"], b["open"])) / rng
    lower = (min(b["close"], b["open"]) - b["low"]) / rng
    label = ("hammer_like" if lower > 0.55 and body < 0.35 else
             "shooting_star_like" if upper > 0.55 and body < 0.35 else
             "strong_green" if b["close"] > b["open"] and body > 0.7 else
             "strong_red" if b["close"] < b["open"] and body > 0.7 else
             "doji_like" if body < 0.1 else "ordinary")
    gap = round(100 * (b["open"] / bars[-2]["close"] - 1), 2) if len(bars) > 1 else None
    return {"label": label, "body_pct_range": round(100 * body),
            "upper_wick_pct": round(100 * upper), "lower_wick_pct": round(100 * lower),
            "gap_pct": gap}

def support_resistance(bars):
    highs, lows = swings(bars, 120)
    price = bars[-1]["close"]
    res = sorted({h for _, h in highs if h > price})[:3]
    sup = sorted({l for _, l in lows if l < price}, reverse=True)[:3]
    return {"resistance": res, "support": sup}

def deep(bars):
    c = ind.closes(bars)
    return {
        "structure": structure(bars),
        "patterns": patterns(bars),
        "candle": candle(bars),
        "macd": macd(c),
        "stochastic14": stochastic(bars),
        "bollinger20": bollinger(c),
        "pivots": pivots(bars),
        "support_resistance": support_resistance(bars),
        "sma": {f"sma{n}": round(ind.sma(c, n), 2) if ind.sma(c, n) else None
                for n in (10, 20, 25, 50, 100, 200)},
        "ema": {f"ema{n}": round(ind.ema(c, n), 2) if ind.ema(c, n) else None
                for n in (10, 20, 50)},
        "returns_pct": {f"ret{n}d": round(100 * ind.ret(c, n), 2) if ind.ret(c, n) is not None else None
                        for n in (5, 20, 60, 120, 252)},
        "note": "patterns are labelled heuristics; official-close confirmation only",
    }
