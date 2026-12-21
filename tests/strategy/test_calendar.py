import pytest
from lab.errors import LabError
from lab.strategy.base import Decision
from lab.strategy.calendar import SellInMay, TurnOfMonth
from tests.helpers import candles
from tests.strategy.test_strategies import FLAT, HOLD


def last(d):
    return candles([(d, 1, 1, 1, 1)])


def test_turn_of_month_window():
    tom = TurnOfMonth()
    assert tom.decide(last("2024-01-26"), FLAT) == Decision(0.0)    # next weekday Mon 29 Jan: 3rd-last weekday
    assert tom.decide(last("2024-01-29"), FLAT) == Decision(1.0)    # next weekday Tue 30 Jan: 2nd-last
    assert tom.decide(last("2024-02-02"), HOLD) == Decision(1.0)    # next weekday Mon 5 Feb: 3rd weekday
    assert tom.decide(last("2024-02-05"), HOLD) == Decision(0.0)    # next weekday Tue 6 Feb: 4th weekday


def test_sell_in_may_window_and_validation():
    s = SellInMay()
    assert s.decide(last("2024-04-30"), HOLD) == Decision(0.0) and s.decide(last("2024-10-31"), FLAT) == Decision(1.0)
    assert s.decide(last("2024-02-15"), FLAT) == Decision(1.0)
    assert SellInMay(out_from_month=9, in_from_month=3).decide(last("2024-06-14"), FLAT) == Decision(1.0)
    with pytest.raises(LabError):
        SellInMay(in_from_month=13)
    with pytest.raises(LabError):
        SellInMay(out_from_month=5, in_from_month=5)
