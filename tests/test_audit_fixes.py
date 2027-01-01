from ayin import indicators as ind
from ayin.technicals import macd

def test_rsi_flat_is_50():
    assert ind.rsi([10.0] * 30) == 50.0

def test_rsi_all_gains_100_all_losses_0():
    assert ind.rsi([float(i) for i in range(30)]) == 100.0
    assert ind.rsi([float(30 - i) for i in range(30)]) == 0.0

def test_atr_wilder_constant_range():
    bars = [{"open": 10, "high": 11, "low": 9, "close": 10, "volume": 1}] * 30
    assert ind.atr(bars) == 2.0

def test_macd_flat_signal_zero_not_none():
    m = macd([10.0] * 60)
    assert m["macd"] == 0 and m["signal"] == 0 and m["hist"] == 0 and m["hist_prev"] == 0
