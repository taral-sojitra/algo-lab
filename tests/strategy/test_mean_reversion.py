import pytest
from lab.errors import LabError
from lab.strategy.base import Decision
from lab.strategy.mean_reversion import Bollinger, DownDays, Ibs, NewLow, Rsi2
from tests.strategy.test_strategies import FLAT, HOLD, ohlc, series


def test_rsi2_buys_a_dip_in_an_uptrend_and_sells_above_sma5():
    dip = list(range(100, 300)) + [290, 280]                  # uptrend, then two down days
    assert Rsi2().decide(series(dip), FLAT) == Decision(1.0)
    assert Rsi2().decide(series(list(range(300, 100, -1)) + [90, 80]), FLAT) == Decision(0.0)   # below SMA200
    assert Rsi2().decide(series(dip + [300]), HOLD) == Decision(0.0)                            # close above SMA5
    assert Rsi2().decide(series(dip + [270]), HOLD) == Decision(1.0)                            # still below: keep


def test_bollinger_and_down_days_and_new_low():
    flat_then_drop = [100.0] * 19 + [101, 99] * 5 + [80]
    assert Bollinger().decide(series(flat_then_drop), FLAT) == Decision(1.0)
    assert Bollinger().decide(series(flat_then_drop + [101]), HOLD) == Decision(0.0)
    assert DownDays().decide(series([10, 9, 8, 7]), FLAT) == Decision(1.0)
    assert DownDays().decide(series([10, 9, 9, 7]), FLAT) == Decision(0.0)                      # an equal close breaks it
    assert DownDays().decide(series([10, 9, 8, 7, 8]), HOLD) == Decision(0.0)
    assert NewLow().decide(series([10, 9, 11, 12, 10, 8]), FLAT) == Decision(1.0)
    assert NewLow().decide(series([10, 9, 11, 12, 10, 8, 13]), HOLD) == Decision(0.0)


def test_ibs_and_flat_bar_and_validation():
    assert Ibs.uses_range and not getattr(Rsi2, "uses_range", False)
    assert Ibs().decide(ohlc([(100, 110, 90, 91)]), FLAT) == Decision(1.0)
    assert Ibs().decide(ohlc([(100, 110, 90, 109)]), HOLD) == Decision(0.0)
    assert Ibs().decide(ohlc([(100, 100, 100, 100)]), FLAT) == Decision(0.0)        # H = L -> IBS 0.5
    with pytest.raises(LabError):
        Ibs(entry=0.8, exit=0.2)
    with pytest.raises(LabError):
        Ibs(entry=0.2, exit=1.2)


def test_rsi_window_grows_with_the_period(monkeypatch):
    seen = []
    monkeypatch.setattr("lab.strategy.mean_reversion.rsi", lambda values, period: seen.append(len(values)) or 50.0)
    assert Rsi2(period=100).warmup_bars == 1000 and Rsi2().warmup_bars == 200
    Rsi2(period=100).decide(series(range(1, 1101)), FLAT)
    assert seen == [1000]
