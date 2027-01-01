"""P0 quality gates for Model Ayin (2027-01-01).

Hard rules -- no silent passes:
* Liquidity: median dollar volume >= $10M and spread <= 0.30%.
* Missing data (None / NaN / non-finite / empty) is a hard fail (NA).
* Cost stress: every candidate is re-checked at x1 / x2 / x3 trading cost.

Pure standard library; no keys, no portfolio data.
"""
from __future__ import annotations

import math
from statistics import median
from typing import Iterable, Optional, Sequence

MIN_MEDIAN_DOLLAR_VOLUME = 10_000_000.0  # $10M
MAX_SPREAD_PCT = 0.30  # percent, e.g. 0.30 means 0.30%
COST_STRESS_MULTIPLIERS = (1.0, 2.0, 3.0)


def _is_missing(value) -> bool:
    if value is None:
        return True
    try:
        return not math.isfinite(float(value))
    except (TypeError, ValueError):
        return True


def median_dollar_volume(closes: Sequence, volumes: Sequence) -> Optional[float]:
    """Median of close*volume; None (NA) if any pair is missing/invalid."""
    if not closes or not volumes or len(closes) != len(volumes):
        return None
    values = []
    for close, volume in zip(closes, volumes):
        if _is_missing(close) or _is_missing(volume):
            return None
        if float(close) <= 0 or float(volume) < 0:
            return None
        values.append(float(close) * float(volume))
    return float(median(values)) if values else None


def liquidity_gate(median_dv=None, spread_pct=None, closes=None, volumes=None) -> dict:
    """Return {'passed': bool, 'reasons': [...], ...}. NA is a hard fail."""
    if median_dv is None and closes is not None and volumes is not None:
        median_dv = median_dollar_volume(closes, volumes)
    reasons = []
    if _is_missing(median_dv):
        reasons.append("NA: median dollar volume missing")
    elif float(median_dv) < MIN_MEDIAN_DOLLAR_VOLUME:
        reasons.append(f"median dollar volume {float(median_dv):,.0f} < 10,000,000")
    if _is_missing(spread_pct):
        reasons.append("NA: spread missing")
    elif float(spread_pct) < 0 or float(spread_pct) > MAX_SPREAD_PCT:
        reasons.append(f"spread {float(spread_pct):.4f}% > 0.30%")
    return {
        "passed": not reasons,
        "reasons": reasons,
        "median_dollar_volume": None if _is_missing(median_dv) else float(median_dv),
        "spread_pct": None if _is_missing(spread_pct) else float(spread_pct),
        "min_median_dollar_volume": MIN_MEDIAN_DOLLAR_VOLUME,
        "max_spread_pct": MAX_SPREAD_PCT,
    }


def cost_stress(expected_return_pct, base_cost_pct) -> dict:
    """Net return at x1/x2/x3 cost. NA input is a hard fail at every level."""
    if _is_missing(expected_return_pct) or _is_missing(base_cost_pct):
        return {"passed": False, "reasons": ["NA: return/cost missing"], "scenarios": {}}
    scenarios = {}
    for mult in COST_STRESS_MULTIPLIERS:
        cost = float(base_cost_pct) * mult
        scenarios[f"x{int(mult)}"] = {
            "multiplier": mult,
            "cost_pct": cost,
            "net_return_pct": float(expected_return_pct) - cost,
        }
    passed = all(s["net_return_pct"] > 0 for s in scenarios.values())
    reasons = [] if passed else ["net return <= 0 under cost stress"]
    return {"passed": passed, "reasons": reasons, "scenarios": scenarios}


def quality_gate(median_dv=None, spread_pct=None, closes=None, volumes=None,
                 expected_return_pct=None, base_cost_pct=None) -> dict:
    """Combined P0 gate: liquidity AND cost stress; any NA fails hard."""
    liquidity = liquidity_gate(median_dv, spread_pct, closes, volumes)
    stress = cost_stress(expected_return_pct, base_cost_pct)
    return {
        "passed": bool(liquidity["passed"] and stress["passed"]),
        "reasons": liquidity["reasons"] + stress["reasons"],
        "liquidity": liquidity,
        "cost_stress": stress,
    }


__all__ = [
    "MIN_MEDIAN_DOLLAR_VOLUME", "MAX_SPREAD_PCT", "COST_STRESS_MULTIPLIERS",
    "median_dollar_volume", "liquidity_gate", "cost_stress", "quality_gate",
]
