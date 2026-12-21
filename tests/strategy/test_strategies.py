import pandas as pd
import pytest
from pytest import approx
from lab.strategy.base import Decision, Portfolio
from lab.strategy.breakout import Breakout
from lab.strategy.trend_filter import TrendFilter
from lab.strategy.registry import get_strategy
from lab.errors import LabError
from tests.helpers import candles

FLAT = Portfolio(1000, 0, None, None)
HOLD = Portfolio(0, 5, 100, None)


def ohlc(rows):   # rows of (open, high, low, close) on consecutive days
    return candles([(str(d.date()), *r) for d, r in zip(pd.date_range("2020-01-01", periods=len(rows)), rows)])


def series(closes):
    return ohlc([(c, c, c, c) for c in closes])


def test_trend_filter_above_below_and_equal():
    tf = TrendFilter()
    assert (tf.warmup_bars, tf.params) == (200, {"sma_days": 200})
    assert tf.decide(series(range(1, 201)), FLAT) == Decision(1.0)
    assert tf.decide(series([*range(1, 200), 50]), FLAT) == Decision(0.0)
    assert tf.decide(series([100] * 200), FLAT) == Decision(0.0)


def breakout_history(last_close):
    return ohlc([(100, 101, 99, 100)] * 55 + [(100, 102, 99, last_close)])


def test_breakout_entry_sets_two_atr_stop():
    b = Breakout()
    assert b.warmup_bars == 56
    d = b.decide(breakout_history(101), FLAT)
    assert d.target_exposure == 1.0 and d.stop_distance == approx(4.1)   # ATR20 = (19*2 + 3)/20
    assert b.decide(breakout_history(100), FLAT) == Decision(0.0)


def test_breakout_exit_on_new_20_day_low_while_holding():
    b = Breakout()
    assert b.decide(breakout_history(99), HOLD) == Decision(0.0)
    assert b.decide(breakout_history(100), HOLD) == Decision(1.0)


def test_registry_casts_and_rejects():
    assert get_strategy("trend_filter", {"sma_days": "150"}) == TrendFilter(sma_days=150)
    assert get_strategy("breakout", {"atr_mult": "2.5"}).atr_mult == 2.5
    with pytest.raises(LabError, match="Available: .*breakout.*trend_filter"):
        get_strategy("ichimoku", {})
    with pytest.raises(LabError, match="sma_days"):
        get_strategy("trend_filter", {"window": "10"})
