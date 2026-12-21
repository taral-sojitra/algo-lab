import numpy as np
import pandas as pd
import pytest
from lab.checks.drawdown import planned_worst_fall


def test_planned_fall_is_zero_for_steady_growth():
    eq = pd.Series(1.01 ** np.arange(40), index=pd.date_range("2010-01-31", periods=40, freq="ME"))
    assert planned_worst_fall(eq, 6, 200, np.random.default_rng(7)) == 0.0


def test_planned_fall_equals_the_only_possible_path():
    eq = pd.Series(0.99 ** np.arange(25), index=pd.date_range("2010-01-31", periods=25, freq="ME"))
    assert planned_worst_fall(eq, 6, 200, np.random.default_rng(7)) == pytest.approx(0.99 ** 24 - 1)


def test_planned_fall_needs_enough_months_and_is_repeatable():
    short = pd.Series([1.0, 1.1, 1.0], index=pd.date_range("2010-01-31", periods=3, freq="ME"))
    assert planned_worst_fall(short, 6, 200, np.random.default_rng(7)) is None
    eq = pd.Series(np.cumprod(1 + np.random.default_rng(1).normal(0.01, 0.06, 120)),
                   index=pd.date_range("2010-01-31", periods=120, freq="ME"))
    a = planned_worst_fall(eq, 6, 500, np.random.default_rng(7))
    assert a == planned_worst_fall(eq, 6, 500, np.random.default_rng(7)) and -1 < a < 0


def test_planned_fall_is_never_milder_than_the_real_worst_fall():
    days = pd.date_range("2010-01-01", "2013-12-31", freq="B")
    values = np.full(len(days), 100.0) * 1.0005 ** np.arange(len(days))
    crash = (days >= "2011-03-08") & (days <= "2011-03-20")
    values[crash] *= 0.6                                            # a 40% dip and recovery inside March
    eq = pd.Series(values, index=days)
    assert planned_worst_fall(eq, 6, 200, np.random.default_rng(7)) <= -0.39
