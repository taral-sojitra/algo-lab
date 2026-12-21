import numpy as np
from lab.strategy.indicators import ema, rsi, sma


def test_indicators():
    v = np.arange(1.0, 11.0)
    assert sma(v, 3) == 9.0 and ema(np.array([1.0, 1.0, 1.0]), 5)[-1] == 1.0
    assert rsi(np.array([1.0, 2, 3, 4]), 2) == 100.0 and rsi(np.array([4.0, 3, 2, 1]), 2) == 0.0
    assert rsi(np.array([5.0, 5, 5]), 2) == 50.0


def test_ema_follows_the_standard_recursion():
    out = ema(np.array([10.0, 20.0]), 3)                       # alpha = 0.5
    assert list(out) == [10.0, 15.0]


def test_rsi_wilder_example():
    # changes +1, -1, +2: seed avg gain 0.5, loss 0.5 over 2; then Wilder: gain (0.5*1+2)/2 = 1.25, loss 0.25 -> RS 5
    assert abs(rsi(np.array([10.0, 11, 10, 12]), 2) - (100 - 100 / 6)) < 1e-9
