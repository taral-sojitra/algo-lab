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


def test_ema_matches_the_recursion_and_is_fast_for_long_windows():
    import time, warnings
    rng = np.random.default_rng(3)
    v = rng.normal(100, 5, 300)
    a, expect = 2 / 21, [v[0]]
    for x in v[1:]:
        expect.append(a * x + (1 - a) * expect[-1])
    assert np.allclose(ema(v, 20), expect)
    t = time.time()
    for _ in range(50):
        ema(rng.normal(100, 5, 2500), 200)
    assert time.time() - t < 0.5
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert ema(np.array([1.0, 2.0, 3.0]), 1).tolist() == [1.0, 2.0, 3.0]
