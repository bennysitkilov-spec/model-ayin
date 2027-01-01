"""Internal history agent: similar past setups, no lookahead (2027-01-01).

Pure stdlib, no network. Input bars come from the data layer; each bar may
carry ``source`` and ``available_ts`` (when the record became knowable).

No-lookahead contract, enforced here rather than assumed:
  * A setup at index i uses only bars[<=i].
  * A past setup is eligible for a decision at index t only if its whole
    forward window is already known at t: i + horizon <= t.
  * If ``available_ts`` is present, a bar (setup bar or forward bar) is
    used only when available_ts <= decision_ts. Records stamped later
    are excluded, never back-filled.
  * Feature scaling (median/IQR) is computed from eligible past setups
    only, so future bars cannot influence distances.
Evaluation is walk-forward only: call once per decision date, in order.
"""
from __future__ import annotations

import math
import statistics
from datetime import date, datetime, timezone

__all__ = ["extract_setup", "forward_return", "find_similar", "history_agent",
           "walk_forward", "HistoryAgent", "FEATURES"]

FEATURES = ("ret_5d", "ret_20d", "ret_60d", "dist_sma50", "rsi14",
            "vol_ratio", "drawdown_60d", "range_pos_60d")
MIN_HISTORY = 61  # ret_60d / 60d windows need 61 closes incl. today


def _num(bar, key):
    try:
        v = float(bar.get(key))
    except (TypeError, ValueError, AttributeError):
        return None
    return v if math.isfinite(v) else None


def _ts(value):
    """Parse an ISO date/datetime to an aware datetime; None if unusable."""
    if value is None:
        return None
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, date):
        dt = datetime(value.year, value.month, value.day)
    else:
        try:
            dt = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
        except ValueError:
            return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _known(bar, decision_ts):
    """True unless the bar proves it became available after the decision."""
    if decision_ts is None:
        return True
    avail = _ts(bar.get("available_ts"))
    return avail is None or avail <= decision_ts


def _closes(bars):
    out = []
    for b in bars or []:
        c = _num(b, "close")
        if c is None or c <= 0:
            return None
        out.append(c)
    return out


def extract_setup(bars, idx=None):
    """Feature dict for bars[idx] using bars[<=idx] only; None if too short."""
    bars = list(bars or [])
    if idx is None:
        idx = len(bars) - 1
    if idx < MIN_HISTORY - 1 or idx >= len(bars):
        return None
    closes = _closes(bars[:idx + 1])
    if closes is None:
        return None
    c = closes[idx]
    gains = losses = 0.0
    for j in range(idx - 13, idx + 1):
        d = closes[j] - closes[j - 1]
        gains += max(d, 0.0)
        losses += max(-d, 0.0)
    rsi = 100.0 if losses == 0 else 100.0 - 100.0 / (1.0 + gains / losses)
    vols = [_num(b, "volume") for b in bars[idx - 59:idx + 1]]
    vol_ratio = None
    if all(v is not None and v >= 0 for v in vols):
        base = sum(vols[:40]) / 40.0
        if base > 0:
            vol_ratio = (sum(vols[40:]) / 20.0) / base
    window = closes[idx - 59:idx + 1]
    hi, lo = max(window), min(window)
    return {
        "ret_5d": c / closes[idx - 5] - 1.0,
        "ret_20d": c / closes[idx - 20] - 1.0,
        "ret_60d": c / closes[idx - 60] - 1.0,
        "dist_sma50": c / (sum(closes[idx - 49:idx + 1]) / 50.0) - 1.0,
        "rsi14": rsi / 100.0,
        "vol_ratio": vol_ratio,
        "drawdown_60d": c / hi - 1.0,
        "range_pos_60d": (c - lo) / (hi - lo) if hi > lo else 0.5,
    }


def forward_return(bars, idx, horizon=20):
    """close[idx+horizon]/close[idx]-1; None if that bar does not exist."""
    bars = list(bars or [])
    if idx < 0 or idx + horizon >= len(bars):
        return None
    a, b = _num(bars[idx], "close"), _num(bars[idx + horizon], "close")
    if not a or a <= 0 or b is None:
        return None
    return b / a - 1.0


def _scale(rows, keys):
    """Median/IQR per feature from eligible past rows only."""
    out = {}
    for k in keys:
        vals = sorted(r[k] for r in rows if r.get(k) is not None)
        if not vals:
            out[k] = (0.0, 1.0)
            continue
        med = statistics.median(vals)
        q1 = vals[len(vals) // 4]
        q3 = vals[(3 * len(vals)) // 4]
        out[k] = (med, (q3 - q1) or (abs(med) or 1.0))
    return out


def find_similar(bars, current_idx=None, horizon=20, k=20, max_distance=None,
                 weights=None, non_overlapping=True, decision_ts=None):
    """Similar past setups + forward-horizon stats, as of the decision bar.

    Returns {status, n, median, win_rate, forward_20d, matches, ...}.
    median/win_rate are None when n == 0 (NA, never invented).
    """
    bars = list(bars or [])
    if current_idx is None:
        current_idx = len(bars) - 1
    result = {"status": "NA_INSUFFICIENT_HISTORY", "horizon": horizon,
              "as_of": None, "n": 0, "median": None, "win_rate": None,
              "forward_20d": {"n": 0, "median": None, "win_rate": None},
              "matches": [], "no_lookahead": True, "walk_forward_only": True}
    if not bars or not 0 <= current_idx < len(bars):
        return result
    cur_bar = bars[current_idx]
    result["as_of"] = cur_bar.get("date")
    result["source"] = cur_bar.get("source")
    result["available_ts"] = cur_bar.get("available_ts")
    dts = _ts(decision_ts) or _ts(cur_bar.get("available_ts")) or _ts(cur_bar.get("date"))
    if not _known(cur_bar, dts):
        result["status"] = "NA_NOT_YET_AVAILABLE"
        return result
    current = extract_setup(bars, current_idx)
    if current is None:
        return result
    result["setup"] = current
    keys = [f for f in FEATURES if current.get(f) is not None]
    w = {f: float((weights or {}).get(f, 1.0)) for f in keys}
    # Eligible past: setup known then, and i+horizon <= current_idx so the
    # forward outcome was already observable at decision time.
    candidates = []
    for i in range(MIN_HISTORY - 1, current_idx - horizon + 1):
        if not (_known(bars[i], dts) and _known(bars[i + horizon], dts)):
            continue
        feat = extract_setup(bars, i)
        fwd = forward_return(bars, i, horizon)
        if feat is None or fwd is None or any(feat.get(f) is None for f in keys):
            continue
        candidates.append((i, feat, fwd))
    if not candidates:
        result["status"] = "NA_NO_ELIGIBLE_PAST"
        return result
    scale = _scale([c[1] for c in candidates], keys)
    scored = []
    for i, feat, fwd in candidates:
        dist = math.sqrt(sum(w[f] * ((feat[f] - current[f]) / scale[f][1]) ** 2
                             for f in keys) / max(sum(w.values()), 1e-9))
        if max_distance is None or dist <= max_distance:
            scored.append((dist, i, fwd))
    scored.sort(key=lambda x: (x[0], x[1]))  # deterministic tie-break: older first
    picked = []
    for dist, i, fwd in scored:
        if non_overlapping and any(abs(i - p[1]) < horizon for p in picked):
            continue  # overlapping forward windows would inflate n
        picked.append((dist, i, fwd))
        if len(picked) >= k:
            break
    if not picked:
        result["status"] = "NA_NO_MATCHES"
        return result
    fwds = [p[2] for p in picked]
    n = len(fwds)
    median = statistics.median(fwds)
    win_rate = sum(1 for x in fwds if x > 0) / n
    result.update({
        "status": "OK", "n": n, "median": median, "win_rate": win_rate,
        "forward_20d": {"n": n, "median": median, "win_rate": win_rate,
                        "horizon": horizon},
        "matches": [{"date": bars[i].get("date"), "index": i,
                     "distance": round(dist, 6),
                     "forward_20d": fwd,
                     "forward_date": bars[i + horizon].get("date"),
                     "source": bars[i].get("source"),
                     "available_ts": bars[i].get("available_ts")}
                    for dist, i, fwd in picked],
    })
    return result


def history_agent(bars, **kwargs):
    """Alias matching the internal-agent naming used in MODEL-AYIN.md."""
    return find_similar(bars, **kwargs)


class HistoryAgent:
    """Stateless wrapper; holds no data between calls (no leakage by state)."""

    def __init__(self, horizon=20, k=20, max_distance=None, non_overlapping=True):
        self.horizon, self.k = horizon, k
        self.max_distance, self.non_overlapping = max_distance, non_overlapping

    def analyze(self, bars, current_idx=None, decision_ts=None):
        return find_similar(bars, current_idx=current_idx, horizon=self.horizon,
                            k=self.k, max_distance=self.max_distance,
                            non_overlapping=self.non_overlapping,
                            decision_ts=decision_ts)


def walk_forward(bars, start_idx=None, end_idx=None, step=1, **kwargs):
    """Yield (idx, result) in date order; each step sees only its own past."""
    bars = list(bars or [])
    start = MIN_HISTORY - 1 + kwargs.get("horizon", 20) if start_idx is None else start_idx
    end = len(bars) - 1 if end_idx is None else min(end_idx, len(bars) - 1)
    for idx in range(start, end + 1, max(step, 1)):
        yield idx, find_similar(bars, current_idx=idx, **kwargs)
