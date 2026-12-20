"""Numbers for a report. Undefined values are None, never NaN."""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date

import numpy as np
import pandas as pd

from lab.engine.backtest import EngineResult


@dataclass(frozen=True)
class Metrics:
    start: date
    end: date
    initial: float
    final_pre_tax: float
    tax: float
    final_after_tax: float
    total_return_after_tax: float
    cagr_after_tax: float | None
    max_drawdown: float
    worst_month: float | None
    losing_months_share: float | None
    volatility_annual: float | None
    time_in_market: float
    trades: int
    win_rate: float | None
    avg_win: float | None
    avg_loss: float | None
    expectancy: float | None
    largest_losses: tuple[float, ...]
    costs_paid: float
    slippage_paid: float
    dividends: float
    yearly_returns: dict[int, float]


def _mean(values) -> float | None:
    return float(np.mean(values)) if len(values) else None


def compute_metrics(result: EngineResult, capital: float) -> Metrics:
    """Tax is whatever the engine paid (settled each April and at the end)."""
    eq = result.equity.set_index("date")["equity"]
    start, end = eq.index[0].date(), eq.index[-1].date()
    final_after_tax = result.final_value
    days = (end - start).days
    growth = final_after_tax / capital
    cagr = (growth ** (365.25 / days) - 1) if days > 0 and growth > 0 else (-1.0 if days > 0 else None)

    drawdown = float((eq / eq.cummax() - 1).min())

    month_ends = eq.resample("ME").last().dropna()
    monthly = month_ends.pct_change().dropna()
    worst_month = float(monthly.min()) if len(monthly) else None
    losing_share = float((monthly < 0).mean()) if len(monthly) else None

    daily = np.log(eq / eq.shift(1)).dropna()
    volatility = float(daily.std(ddof=1) * math.sqrt(252)) if len(daily) >= 2 else None

    year_ends = eq.resample("YE").last().dropna()
    bases = [float(eq.iloc[0])] + [float(v) for v in year_ends.iloc[:-1]]
    yearly = {int(ts.year): float(v / b - 1) for ts, v, b in zip(year_ends.index, year_ends, bases)}

    pnls = [t.pnl for t in result.trades]
    wins = [p for p in pnls if p > 0]
    losses = [p for p in pnls if p < 0]

    return Metrics(
        start=start, end=end, initial=capital,
        final_pre_tax=result.final_value + result.tax_paid, tax=result.tax_paid,
        final_after_tax=final_after_tax,
        total_return_after_tax=final_after_tax / capital - 1, cagr_after_tax=cagr,
        max_drawdown=drawdown, worst_month=worst_month, losing_months_share=losing_share,
        volatility_annual=volatility,
        time_in_market=float((result.equity["units"] > 0).mean()),
        trades=len(pnls),
        win_rate=(len(wins) / len(pnls)) if pnls else None,
        avg_win=_mean(wins), avg_loss=_mean(losses), expectancy=_mean(pnls),
        largest_losses=tuple(float(x) for x in sorted(losses)[:3]),
        costs_paid=result.costs_paid, slippage_paid=result.slippage_paid, dividends=result.dividends,
        yearly_returns=yearly,
    )
