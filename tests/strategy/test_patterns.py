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


def test_near_misses_for_hammer_star_and_soldiers():
    falling = [(100 - i, 101 - i, 99 - i, 100 - i) for i in range(6)]
    assert Hammer().decide(ohlc(falling + [(95, 95.5, 90, 95.2)]), FLAT) == Decision(0.0)        # upper shadow > body
    assert MorningStar().decide(ohlc([(110, 111, 99, 100), (99, 104, 97, 103), (100, 108, 99.5, 107)]), FLAT) == Decision(0.0)
    assert ThreeSoldiers().decide(ohlc([(100, 103, 99, 102), (99, 105, 98, 104), (103, 107, 102, 106)]), FLAT) == Decision(0.0)


def test_hold_timing_through_the_engine():
    from datetime import date
    from lab.engine.backtest import EngineSettings, run_engine
    from lab.engine.costs import CostModel
    from tests.helpers import zero_costs
    rows = [(100, 101, 99, 100)] * 5 + [(105, 106, 99, 100), (99, 107, 98, 106)] + [(106, 107, 105, 106)] * 20
    data = ohlc(rows)
    result = run_engine(data, Engulfing(), data["date"].iloc[0].date(),
                        EngineSettings(1_000_000, 0.0, 0.0, 0.0, CostModel(zero_costs())))
    dates = [d.date() for d in data["date"]]
    assert [(t.entry_date, t.exit_date) for t in result.trades] == [(dates[7], dates[17])]   # bought day 7, sold 10 bars later


def test_registered_defaults_are_pinned_to_the_pre_registration():
    from lab.strategy.registry import BATCH_1, get_strategy
    expected = {
        "sma_cross": {"fast": 50, "slow": 200}, "tsmom": {"lookback": 252},
        "macd": {"fast": 12, "slow": 26, "signal": 9},
        "rsi2": {"period": 2, "entry": 10.0, "trend": 200, "exit_sma": 5}, "bollinger": {"n": 20, "k": 2.0},
        "ibs": {"entry": 0.2, "exit": 0.8}, "down_days": {"days": 3}, "new_low": {"days": 5},
        "turn_of_month": {"before": 2, "after": 3}, "sell_in_may": {"out_from_month": 5, "in_from_month": 11},
        "engulfing": {"hold": 10}, "hammer": {"trend": 5, "hold": 10}, "morning_star": {"hold": 10},
        "three_soldiers": {"hold": 10}, "inside_bar": {"hold": 10},
    }
    assert {name: get_strategy(name, {}).params for name in BATCH_1} == expected
