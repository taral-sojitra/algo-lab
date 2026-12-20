from dataclasses import dataclass, field
from datetime import date
from typing import ClassVar
import pandas as pd
import pytest
from pytest import approx
from lab.engine.backtest import EngineSettings, run_engine
from lab.engine.costs import CostModel
from lab.errors import LabError
from lab.strategy.base import Decision
from tests.helpers import candles, etf_costs, simple_tax, zero_costs

BARS = [("2024-01-01", 100, 101, 99, 100), ("2024-01-02", 102, 104, 101, 103),
        ("2024-01-03", 105, 106, 104, 105), ("2024-01-04", 104, 105, 95, 96),
        ("2024-01-05", 97, 98, 96, 97)]
D1, D2, D3, D4, D5 = (date(2024, 1, d) for d in range(1, 6))


@dataclass
class Scripted:
    plan: dict = field(default_factory=dict)          # date -> Decision
    default: Decision = Decision(0.0)
    name: ClassVar[str] = "scripted"
    warmup_bars: int = 1
    params: dict = field(default_factory=dict)
    seen: list = field(default_factory=list)

    def decide(self, history, portfolio):
        today = history["date"].iloc[-1].date()
        self.seen.append((len(history), today))
        return self.plan.get(today, self.default)


def settings(capital=1000, costs=None, cash=0.0, drag=0.0, div=0.0, tax=None):
    return EngineSettings(capital, cash, drag, div, CostModel(costs or zero_costs()), tax)


def go(strat, bars=BARS, start=D1, **kw):
    return run_engine(candles(bars), strat, start, settings(**kw))


def test_decision_at_close_fills_next_open_and_open_position_ends_at_last_close():
    r = go(Scripted(default=Decision(1.0)))
    t = r.trades[0]
    assert (t.entry_date, t.entry_price, t.exit_reason, t.exit_price) == (D2, 102, "end", 97)
    assert r.final_value == approx(1000 / 102 * 97)


def test_sell_signal_exits_at_next_open():
    r = go(Scripted({D1: Decision(1.0), D2: Decision(1.0)}))
    assert (r.trades[0].exit_date, r.trades[0].exit_price, r.trades[0].exit_reason) == (D4, 104, "signal")


def test_stop_hit_intraday_exits_at_stop():
    r = go(Scripted({D1: Decision(1.0, 5.0)}, default=Decision(1.0)))
    assert (r.trades[0].exit_date, r.trades[0].exit_price, r.trades[0].exit_reason) == (D4, 97, "stop")


def test_gap_through_stop_exits_at_open():
    bars = BARS[:3] + [("2024-01-04", 94, 96, 93, 95), BARS[4]]
    r = go(Scripted({D1: Decision(1.0, 5.0)}, default=Decision(1.0)), bars=bars)
    assert (r.trades[0].exit_price, r.trades[0].exit_reason) == (94, "stop_gap")


def test_stop_is_active_on_the_fill_day():
    r = go(Scripted({D1: Decision(1.0, 1.0)}))
    assert (r.trades[0].entry_date, r.trades[0].exit_date, r.trades[0].exit_price) == (D2, D2, 101)


def test_cash_earns_interest_by_calendar_days():
    assert go(Scripted(), cash=0.10).final_value == approx(1000 * 1.1 ** (4 / 365))


def test_costs_and_slippage_on_entry():
    r = go(Scripted({D1: Decision(1.0)}), capital=1_000_000, costs=etf_costs())
    t = r.trades[0]
    assert t.entry_price == approx(102.051) and t.entry_units == approx(9797.1683178)
    assert t.buy_costs == approx(189.1402124)


def test_dividends_are_reinvested_and_expense_drag_applies_while_held():
    r = go(Scripted(default=Decision(1.0)), drag=0.0365, div=0.0365)
    assert r.dividends == approx(0.29803867) and r.final_value == approx(950.97504102)
    assert r.equity["cash"].iloc[-1] == approx(0.0)          # dividends do not pile up as idle cash


def test_strategy_never_sees_future_bars():
    s = Scripted(default=Decision(1.0))
    r1 = go(s)
    assert s.seen == [(1, D1), (2, D2), (3, D3), (4, D4)]
    changed = BARS[:3] + [("2024-01-04", 50, 51, 49, 50), ("2024-01-05", 60, 61, 59, 60)]
    r2 = go(Scripted(default=Decision(1.0)), bars=changed)
    assert r1.equity.iloc[:3].equals(r2.equity.iloc[:3])


def test_trading_starts_at_start_but_history_is_complete():
    s = Scripted(default=Decision(1.0))
    r = go(s, start=D3)
    assert s.seen[0] == (3, D3) and r.equity["date"].iloc[0] == pd.Timestamp(D3)
    assert r.trades[0].entry_date == D4


def test_only_zero_or_full_exposure():
    with pytest.raises(LabError, match="exposure"):
        go(Scripted(default=Decision(0.5)))


def test_tax_on_a_gain_is_set_aside_then_paid_in_april():
    bars = [("2024-03-01", 100, 100, 100, 100), ("2024-03-04", 100, 100, 100, 100),
            ("2024-03-05", 150, 150, 150, 150), ("2024-03-06", 150, 150, 150, 150),
            ("2024-04-01", 150, 150, 150, 150), ("2024-04-02", 150, 150, 150, 150)]
    plan = {date(2024, 3, 1): Decision(1.0), date(2024, 3, 4): Decision(0.0)}
    r = go(Scripted(plan, default=Decision(1.0)), bars=bars, start=date(2024, 3, 1), tax=simple_tax())
    # sold 10 units at 150 on 5 Mar: gain 500, short-term tax 100 is set aside, not reinvested
    assert r.trades[1].entry_units == approx(1400 / 150)
    assert r.equity.set_index("date").loc["2024-04-01", "cash"] == approx(0.0)   # paid in April
    assert r.tax_paid == approx(100) and r.final_value == approx(1400)


def test_cash_interest_is_taxed():
    bars = [("2024-04-01", 100, 100, 100, 100), ("2024-04-08", 100, 100, 100, 100)]
    r = go(Scripted(), bars=bars, start=date(2024, 4, 1), cash=0.10, tax=simple_tax())
    assert r.tax_paid == approx(0.54886141) and r.final_value == approx(1001.28067662)


def test_gain_still_open_at_the_end_is_taxed_at_the_end():
    bars = [("2024-04-01", 100, 100, 100, 100), ("2024-04-02", 100, 100, 100, 100),
            ("2024-04-03", 150, 150, 150, 150)]
    r = go(Scripted(default=Decision(1.0)), bars=bars, start=date(2024, 4, 1), tax=simple_tax())
    assert r.trades[-1].exit_reason == "end" and r.tax_paid == approx(100) and r.final_value == approx(1400)


@pytest.mark.parametrize("distance", [float("nan"), float("inf"), 0.0, -2.0])
def test_invalid_stop_distance_is_refused(distance):
    with pytest.raises(LabError, match="stop distance"):
        go(Scripted({D1: Decision(1.0, distance)}))
