"""One backtest run: the strategy and buy-and-hold over the same window, data, costs and tax."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Literal

import pandas as pd

from lab.config import LabConfig
from lab.engine.backtest import EngineResult, EngineSettings, run_engine
from lab.engine.costs import CostModel
from lab.errors import LabError
from lab.holdout import holdout_window
from lab.results.metrics import Metrics, compute_metrics
from lab.results.tax import estimate_tax
from lab.strategy.buy_and_hold import BuyAndHold
from lab.strategy.registry import get_strategy


@dataclass(frozen=True)
class RunSpec:
    strategy: str
    params: dict = field(default_factory=dict)
    symbol: str = "NSE:NIFTY 50"
    data_source: Literal["kite", "synthetic"] = "kite"
    start: date | None = None
    end: date | None = None
    unlock_holdout: bool = False
    unlock_reason: str | None = None


@dataclass(frozen=True)
class RunOutcome:
    spec: RunSpec
    strategy_name: str
    strategy_params: dict
    start: date
    end: date
    strategy: EngineResult
    benchmark: EngineResult
    strategy_metrics: Metrics
    benchmark_metrics: Metrics
    dividend_method: str


def _dividend_method(yield_annual: float) -> str:
    if yield_annual == 0:
        return "No dividend adjustment (ETF price series)"
    return (f"Estimated dividends of {yield_annual * 100:.2f}% a year reinvested by strategy and benchmark "
            "while invested (approximates a total-return index)")


def run_backtest(spec: RunSpec, cfg: LabConfig, store) -> RunOutcome:
    inst = cfg.instrument(spec.symbol)
    data = store.read(spec.symbol)
    if data.empty:
        command = "lab data synthetic" if spec.data_source == "synthetic" else "lab data update"
        raise LabError(f"No {spec.data_source} data for {spec.symbol}. Run `{command}` first.")
    data = holdout_window(data, holdout_start=cfg.run.holdout_start, start=spec.start, end=spec.end,
                          unlock=spec.unlock_holdout, reason=spec.unlock_reason,
                          min_reason_chars=cfg.run.min_unlock_reason_chars)

    strategy = get_strategy(spec.strategy, spec.params)
    warm = strategy.warmup_bars
    if len(data) < warm:
        raise LabError(f"Not enough history for {strategy.name} on {spec.symbol}: it needs {warm} bars "
                       f"and only {len(data)} are available in this window.")
    earliest = data["date"].iloc[warm - 1].date()
    start = spec.start or earliest
    if start < earliest:
        raise LabError(f"Earliest start for {strategy.name} on {spec.symbol} is {earliest.isoformat()} "
                       f"(needs {warm} bars of history)")
    window = data[data["date"] >= pd.Timestamp(start)]
    if len(window) < 2:
        raise LabError("The test window has fewer than 2 trading days, so no trade could happen. "
                       "Widen --start/--end.")
    start = window["date"].iloc[0].date()

    settings = EngineSettings(cfg.run.capital_inr, cfg.run.cash_rate_annual, inst.expense_drag_annual,
                              inst.dividend_yield_annual, CostModel(cfg.costs))
    strat_result = run_engine(data, strategy, start, settings)
    bench_result = run_engine(data, BuyAndHold(), start, settings)
    strat_metrics = compute_metrics(strat_result, cfg.run.capital_inr, estimate_tax(strat_result.trades, cfg.tax))
    bench_metrics = compute_metrics(bench_result, cfg.run.capital_inr, estimate_tax(bench_result.trades, cfg.tax))
    return RunOutcome(spec, strategy.name, strategy.params, start, data["date"].iloc[-1].date(),
                      strat_result, bench_result, strat_metrics, bench_metrics,
                      _dividend_method(inst.dividend_yield_annual))
