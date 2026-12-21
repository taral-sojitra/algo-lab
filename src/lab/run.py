"""One backtest run: the strategy and buy-and-hold over the same window, data, costs and tax."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from typing import Literal

import pandas as pd

from lab.config import CostConfig, InstrumentConfig, LabConfig
from lab.data.validate import validate
from lab.engine.backtest import EngineResult, EngineSettings, run_engine
from lab.engine.costs import CostModel
from lab.errors import LabError
from lab.holdout import holdout_window
from lab.results.metrics import Metrics, compute_metrics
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
    holdout_start: date | None = None                               # the hold-out start this run respected
    data_issues: dict[str, int] = field(default_factory=dict)      # problem counts in the data used
    data_issue_examples: list[str] = field(default_factory=list)   # first few, "date kind detail"


def _dividend_method(yield_annual: float) -> str:
    if yield_annual == 0:
        return "No dividend adjustment (ETF price series)"
    return (f"Estimated dividends of {yield_annual * 100:.2f}% a year reinvested by strategy and benchmark "
            "while invested (approximates a total-return index)")


def engine_settings(cfg: LabConfig, inst: InstrumentConfig, costs: CostConfig | None = None) -> EngineSettings:
    """The engine settings every run of this instrument uses; `costs` overrides cfg.costs."""
    return EngineSettings(cfg.run.capital_inr, cfg.run.cash_rate_annual, inst.expense_drag_annual,
                          inst.dividend_yield_annual, CostModel(costs or cfg.costs), cfg.tax)


def run_backtest(spec: RunSpec, cfg: LabConfig, store, holdout_start: date | None = None) -> RunOutcome:
    """holdout_start overrides the config value (lab.record passes the pinned one)."""
    holdout_start = holdout_start or cfg.run.holdout_start
    inst = cfg.instrument(spec.symbol)
    data = store.read(spec.symbol)
    if data.empty:
        command = "lab data synthetic" if spec.data_source == "synthetic" else "lab data update"
        raise LabError(f"No {spec.data_source} data for {spec.symbol}. Run `{command}` first.")
    data = holdout_window(data, holdout_start=holdout_start, start=spec.start, end=spec.end,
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
    # Check only the candles this run can use: its warm-up history plus the test window.
    first_used = max(0, int(window.index[0]) - warm + 1)
    issues = _check_data(data.iloc[first_used:].reset_index(drop=True), inst, cfg, store)

    settings = engine_settings(cfg, inst)
    strat_result = run_engine(data, strategy, start, settings)
    bench_result = run_engine(data, BuyAndHold(), start, settings)
    strat_metrics = compute_metrics(strat_result, cfg.run.capital_inr)
    bench_metrics = compute_metrics(bench_result, cfg.run.capital_inr)
    return RunOutcome(spec, strategy.name, strategy.params, start, data["date"].iloc[-1].date(),
                      strat_result, bench_result, strat_metrics, bench_metrics,
                      _dividend_method(inst.dividend_yield_annual), holdout_start,
                      dict(Counter(i.kind for i in issues)),
                      [f"{i.date} {i.kind} {i.detail}" for i in issues[:5]])


def _check_data(data: pd.DataFrame, inst, cfg: LabConfig, store) -> list:
    """Validate exactly the candles this run used, so problems reach the report."""
    reference = None
    if inst.symbol != cfg.data.reference_symbol:
        ref = store.read(cfg.data.reference_symbol)
        if not ref.empty:
            reference = ref[(ref["date"] >= data["date"].iloc[0]) & (ref["date"] <= data["date"].iloc[-1])]
    return validate(data, has_volume=inst.kind == "etf", jump_threshold=cfg.data.jump_threshold,
                    reference=reference, max_gap_weekdays=cfg.data.max_gap_weekdays,
                    accepted_dates=inst.accepted_dates, stale_open_share=cfg.data.stale_open_share)
