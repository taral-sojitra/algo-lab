from datetime import date
import numpy as np
import pytest
from lab.checks.random_timing import (holding_periods, random_schedules, required_share, runs_needed,
                                      schedule_strategy)
from lab.data.synthetic import make_synthetic
from lab.engine.backtest import EngineSettings, run_engine
from lab.engine.costs import CostModel
from tests.helpers import zero_costs


def test_share_rules():
    assert required_share(0.95, 1) == pytest.approx(0.95) and required_share(0.95, 5) == pytest.approx(0.99)
    assert runs_needed(1000, 0.95) == 1000 and runs_needed(1000, 0.99) == 2000


def test_schedules_keep_count_and_periods_and_never_overlap():
    rng = np.random.default_rng(7)
    for sched in random_schedules(300, [5, 40, 12, 1], 200, rng):
        assert sorted(b - a for a, b in sched) == [1, 5, 12, 40]
        assert all(1 <= a < b <= 299 for a, b in sched)
        assert all(nxt[0] >= prev[1] + 1 for prev, nxt in zip(sched, sched[1:]))


def test_schedules_are_repeatable_and_vary():
    a = random_schedules(300, [5, 40], 20, np.random.default_rng(7))
    assert a == random_schedules(300, [5, 40], 20, np.random.default_rng(7)) and len({tuple(s) for s in a}) > 1


def test_too_dense_raises():
    with pytest.raises(ValueError, match="too dense"):
        random_schedules(5, [3, 3], 1, np.random.default_rng(7))


def test_replayed_schedule_fills_on_the_planned_bars():
    data = make_synthetic(date(2020, 1, 1), date(2021, 12, 31), seed=3)
    dates = [d.date() for d in data["date"]][250:]
    settings = EngineSettings(1_000_000, 0.0, 0.0, 0.0, CostModel(zero_costs()))
    result = run_engine(data, schedule_strategy([(10, 30), (50, 51)], dates), dates[0], settings)
    assert [(t.entry_date, t.exit_date) for t in result.trades] == [(dates[10], dates[30]), (dates[50], dates[51])]
    assert holding_periods(result.trades, dates) == [20, 1]


def test_row_lookup_gives_the_same_trades_as_date_lookup():
    data = make_synthetic(date(2020, 1, 1), date(2021, 12, 31), seed=3)
    dates = [d.date() for d in data["date"]][250:]
    settings = EngineSettings(1_000_000, 0.0, 0.0, 0.0, CostModel(zero_costs()))
    sched = [(10, 30), (50, 51), (100, len(dates) - 1)]
    by_date = run_engine(data, schedule_strategy(sched, dates), dates[0], settings)
    by_row = run_engine(data, schedule_strategy(sched, dates, first_row=250), dates[0], settings)
    assert by_row.trades == by_date.trades and by_row.final_value == by_date.final_value


def test_bar_counts_the_strategy_among_the_runs():
    from lab.checks.random_timing import beats_required
    r = required_share(0.9, 6)                                         # 0.98333...
    assert beats_required(1181, 1200, r)                               # (1200 + 1) x r = 1180.98 -> needs 1181
    assert not beats_required(1180, 1200, r)
    assert beats_required(380, 399, 0.95) and not beats_required(379, 399, 0.95)   # exactly on the bar passes


def test_placements_counts_distinct_positions():
    from lab.checks.random_timing import placements
    assert placements(10, [8]) == 1 and placements(10, [7]) == 2 and placements(300, [5, 40]) > 10_000
