from datetime import date
import pandas as pd
from pytest import approx
from lab.engine.backtest import EngineResult
from lab.engine.trade import Trade
from lab.results.metrics import compute_metrics
from lab.results.tax import TaxEstimate


def result(dates, equity, units=None, trades=(), final=None):
    df = pd.DataFrame({"date": pd.to_datetime(dates), "cash": 0.0, "units": units or [0.0] * len(dates),
                       "close": 1.0, "equity": equity})
    return EngineResult(df, list(trades), final if final is not None else equity[-1], 0.0, 0.0, 0.0)


def pnl_trade(p):
    return Trade(date(2024, 1, 2), 100, 1, 0, date(2024, 1, 9), 100 + p, 1, 0, 0, "signal")


NO_TAX = TaxEstimate(0.0, {})


def test_drawdown_return_and_time_in_market():
    m = compute_metrics(result(["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04"], [100, 110, 99, 120],
                               units=[0, 1, 1, 0]), 100, NO_TAX)
    assert m.max_drawdown == approx(-0.1) and m.total_return_after_tax == approx(0.2)
    assert m.time_in_market == 0.5


def test_cagr_after_tax_over_two_years():
    m = compute_metrics(result(["2022-01-01", "2024-01-01"], [100, 131]), 100, TaxEstimate(10.0, {}))
    assert m.final_after_tax == 121 and m.cagr_after_tax == approx(0.1000718, rel=1e-6)


def test_monthly_and_yearly_returns():
    m = compute_metrics(result(["2024-01-31", "2024-02-29", "2024-03-29"], [100, 90, 99]), 100, NO_TAX)
    assert m.worst_month == approx(-0.1) and m.losing_months_share == 0.5
    y = compute_metrics(result(["2023-06-30", "2023-12-29", "2024-12-31"], [100, 110, 99]), 100, NO_TAX)
    assert y.yearly_returns == {2023: approx(0.10), 2024: approx(-0.10)}


def test_trade_statistics():
    m = compute_metrics(result(["2024-01-01", "2024-01-10"], [100, 160],
                               trades=[pnl_trade(p) for p in (100, -50, 30, -20)]), 100, NO_TAX)
    assert (m.trades, m.win_rate, m.avg_win, m.avg_loss, m.expectancy) == (4, 0.5, 65, -35, 15)
    assert m.largest_losses == (-50, -20)


def test_zero_trades_give_none_not_nan():
    m = compute_metrics(result(["2024-01-01"], [100]), 100, NO_TAX)
    assert (m.trades, m.win_rate, m.avg_win, m.avg_loss, m.expectancy) == (0, None, None, None, None)
    assert m.largest_losses == () and m.volatility_annual is None and m.worst_month is None
    assert m.cagr_after_tax is None
