"""Extra checks: patterns, liquidity, options placeholder."""
def liquidity(avg_dollar_volume):
    return "high" if avg_dollar_volume>50_000_000 else "medium" if avg_dollar_volume>5_000_000 else "low"
def pattern_hint(closes):
    if len(closes)<20: return "insufficient"
    return "higher_highs" if closes[-1]>max(closes[-20:-1]) else "no_breakout"
