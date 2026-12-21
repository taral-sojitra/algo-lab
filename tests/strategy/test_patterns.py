from lab.strategy.base import Decision, Portfolio
from lab.strategy.patterns import Engulfing, Hammer, InsideBar, MorningStar, ThreeSoldiers, bars_held
from tests.strategy.test_strategies import FLAT, ohlc


def test_patterns_fire_on_their_shapes():
    assert Engulfing().decide(ohlc([(105, 106, 99, 100), (99, 107, 98, 106)]), FLAT) == Decision(1.0)
    hammer_day = [(100 - i, 101 - i, 99 - i, 100 - i) for i in range(6)] + [(95, 95.3, 90, 95.2)]
    assert Hammer().decide(ohlc(hammer_day), FLAT) == Decision(1.0)
    assert MorningStar().decide(ohlc([(110, 111, 99, 100), (99, 100, 97, 99.5), (100, 108, 99.5, 107)]), FLAT) == Decision(1.0)
    assert ThreeSoldiers().decide(ohlc([(100, 103, 99, 102), (101, 105, 100, 104), (103, 107, 102, 106)]), FLAT) == Decision(1.0)
    assert InsideBar().decide(ohlc([(100, 110, 90, 100), (100, 105, 95, 101), (101, 112, 100, 111)]), FLAT) == Decision(1.0)


def test_near_misses_do_not_fire():
    assert Engulfing().decide(ohlc([(105, 106, 99, 100), (101, 107, 98, 106)]), FLAT) == Decision(0.0)   # opens above
    assert InsideBar().decide(ohlc([(100, 110, 90, 100), (100, 111, 95, 101), (101, 112, 100, 111)]), FLAT) == Decision(0.0)


def test_patterns_ignore_flat_bars():
    flat = ohlc([(100, 100, 100, 100)] * 8)
    for s in (Engulfing(), Hammer(), MorningStar(), ThreeSoldiers(), InsideBar()):
        assert s.uses_range and s.decide(flat, FLAT) == Decision(0.0)


def test_hold_exits_after_hold_bars_and_survives_a_missing_entry_date():
    h = ohlc([(100, 101, 99, 100)] * 20)
    dates = list(h["date"])
    held = lambda d: Portfolio(0, 5, 100, d.date())
    assert bars_held(h, dates[-9].date()) == 8
    assert Engulfing().decide(h, held(dates[-9])) == Decision(1.0)       # 8 bars held
    assert Engulfing().decide(h, held(dates[-10])) == Decision(0.0)      # 9 bars held -> sell at next open (10th)
    gap = h.drop(index=10).reset_index(drop=True)
    assert Engulfing().decide(gap, held(dates[10])) == Decision(0.0)     # entry day missing: counted from the gap
    assert Engulfing().decide(h, Portfolio(0, 5, 100, None)) == Decision(0.0)   # unknown entry: never hold forever
