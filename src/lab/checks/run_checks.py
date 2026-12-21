"""The six robustness checks behind `lab check`, plus the worst fall to plan for.

"Edge" is the strategy's yearly growth after costs and tax minus buy-and-hold's over the same days,
in percentage points. Every window ends before the hold-out; nothing here can open it.
"""
from __future__ import annotations

import dataclasses
import math
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

import numpy as np
import pandas as pd

from lab.checks.drawdown import planned_worst_fall
from lab.checks.neighbours import neighbour_params
from lab.checks.random_timing import (beats_required, holding_periods, placements, random_schedules,
                                      required_share, runs_needed, schedule_strategy)
from lab.config import CostConfig, InstrumentConfig, LabConfig
from lab.engine.backtest import run_engine
from lab.errors import LabError
from lab.results.report import pct
from lab.run import RunOutcome, RunSpec, engine_settings, run_backtest
from lab.strategy.registry import get_strategy

NAMES = {1: "Beats buy-and-hold", 2: "Beats random timing", 3: "Costs doubled", 4: "Nearby settings",
         5: "Both halves", 6: "Other indexes"}


@dataclass(frozen=True)
class CheckResult:
    number: int
    name: str
    passed: bool
    detail: str


@dataclass(frozen=True)
class CheckReport:
    results: tuple[CheckResult, ...]
    planned_fall_strategy: float | None
    planned_fall_benchmark: float | None
    reshuffles: int
    variants_total: int = 0      # the variant count the random-timing bar used
    settings: dict = dataclasses.field(default_factory=dict)    # everything needed to reproduce the scorecard

    @property
    def verdict(self) -> str:
        return "PASS" if len(self.results) == len(NAMES) and all(c.passed for c in self.results) else "FAIL"

    @property
    def failed(self) -> int:
        return sum(not c.passed for c in self.results)

    def to_dict(self) -> dict:
        return {"verdict": self.verdict, "failed": self.failed,
                "results": [dataclasses.asdict(c) for c in self.results],
                "planned_fall_strategy": self.planned_fall_strategy,
                "planned_fall_benchmark": self.planned_fall_benchmark, "reshuffles": self.reshuffles,
                "variants_total": self.variants_total, "settings": self.settings}


def edge(o: RunOutcome) -> float | None:
    s, b = o.strategy_metrics.cagr_after_tax, o.benchmark_metrics.cagr_after_tax
    return None if s is None or b is None else (s - b) * 100


def _points(e: float | None) -> str:
    return "no result" if e is None else f"{e:+.1f}"


def _share(x: float) -> str:
    """Up to two decimals, rounded down, so a share or a bar is never shown higher than it is."""
    shown = math.floor(x * 10_000 + 1e-9) / 100
    return f"{shown:.2f}".rstrip("0").rstrip(".") + "%"


def majority(wins: int, usable: int) -> bool:
    """More than half of the usable indexes; none usable never passes."""
    return usable > 0 and wins > usable / 2


def _ok(e: float | None) -> bool:
    return e is not None and e > 0


def _result(number: int, passed: bool, detail: str) -> CheckResult:
    return CheckResult(number, NAMES[number], bool(passed), detail)


def _run(spec: RunSpec, cfg: LabConfig, store, holdout_start: date) -> tuple[RunOutcome | None, str | None]:
    try:
        return run_backtest(spec, cfg, store, holdout_start=holdout_start), None
    except LabError as exc:
        return None, f"could not run: {exc}"


def _window_dates(main: RunOutcome) -> list[date]:
    return [d.date() for d in main.strategy.equity["date"]]


def _earliest(data: pd.DataFrame, warmup_bars: int) -> date | None:
    return data["date"].iloc[warmup_bars - 1].date() if len(data) >= warmup_bars else None


def doubled_costs(c: CostConfig) -> CostConfig:
    return dataclasses.replace(c, **{f.name: getattr(c, f.name) * 2 for f in dataclasses.fields(c)
                                     if f.name != "verified"})


def split_halves(dates: list[date]) -> tuple[tuple[date, date], tuple[date, date]]:
    """Equal numbers of trading days; the first half gets the smaller one when the count is odd."""
    mid = len(dates) // 2
    first = dates[:mid] or dates[:1]
    return (first[0], first[-1]), (dates[mid], dates[-1])


FLAT_SHARE_LIMIT = 0.10      # above this share of one-price days, an index has no usable daily highs and lows


def flat_share(data: pd.DataFrame, start: date, end: date) -> float:
    """Share of days in [start, end] with open = high = low = close (one price a day)."""
    w = data[(data["date"] >= pd.Timestamp(start)) & (data["date"] <= pd.Timestamp(end))]
    if w.empty:
        return 0.0
    flat = (w["open"] == w["high"]) & (w["high"] == w["low"]) & (w["low"] == w["close"])
    return float(flat.mean())


def other_indexes(cfg: LabConfig, symbol: str) -> list[InstrumentConfig]:
    return [i for i in cfg.instruments if i.kind == "index" and i.symbol != symbol and i.test_from is not None]


def check_beats_buy_and_hold(main: RunOutcome) -> CheckResult:
    s, b = main.strategy_metrics.cagr_after_tax, main.benchmark_metrics.cagr_after_tax
    return _result(1, _ok(edge(main)), f"{pct(s)} vs {pct(b)} a year")


def check_random_timing(main: RunOutcome, cfg: LabConfig, store, variants: int, rng: np.random.Generator,
                        progress: Callable[[str], None]) -> CheckResult:
    required = required_share(cfg.checks.base_share, variants)
    count = runs_needed(cfg.checks.random_runs, required)
    trades = main.strategy.trades
    if not trades:
        return _result(2, False, "no trades to compare with random timing")
    dates = _window_dates(main)
    periods = holding_periods(trades, dates)
    room = placements(len(dates), periods)
    if room == 0:
        return _result(2, False, "trades too dense to place at random")
    if room < math.ceil(1 / (1 - required) - 1e-9):
        return _result(2, False, f"too little room to place trades at random (only {room:,} different placements)")
    schedules = random_schedules(len(dates), periods, count, rng)
    data = store.read(main.spec.symbol)
    data = data[data["date"] <= pd.Timestamp(main.end)].reset_index(drop=True)
    settings = engine_settings(cfg, cfg.instrument(main.spec.symbol))
    first_row = int(np.searchsorted(data["date"].to_numpy(), np.datetime64(main.start)))
    progress(f"Random timing: {count:,} backtests (must beat {_share(required)} of them) ...")
    step = max(1, count // 10)
    wins = 0
    for i, s in enumerate(schedules, 1):
        final = run_engine(data, schedule_strategy(s, dates, first_row), main.start, settings).final_value
        wins += final < main.strategy.final_value
        if i % step == 0 or i == count:
            progress(f"  random timing {i:,} of {count:,}")
    return _result(2, beats_required(wins, count, required),
                   f"better than {_share(wins / count)} of {count:,} random runs (needs {_share(required)})")


def check_costs_doubled(main: RunOutcome, cfg: LabConfig, store, holdout_start: date) -> CheckResult:
    doubled = dataclasses.replace(cfg, costs=doubled_costs(cfg.costs))
    o, err = _run(dataclasses.replace(main.spec, start=main.start, end=main.end), doubled, store, holdout_start)
    if err:
        return _result(3, False, err)
    e = edge(o)
    return _result(3, _ok(e), f"{_points(e)} points a year")


def check_nearby_settings(main: RunOutcome, cfg: LabConfig, store, holdout_start: date) -> CheckResult:
    variants, skipped = neighbour_params(main.strategy_name, main.strategy_params, cfg.checks.neighbour_step)
    if not variants:
        return _result(4, False, "no nearby settings to test" + (f"; skipped: {', '.join(skipped)}" if skipped else ""))
    data = store.read(main.spec.symbol)
    items, later, problems, all_ok = [], [], [], True
    for label, params in variants:
        start = main.start
        earliest = _earliest(data, get_strategy(main.strategy_name, params).warmup_bars)
        if earliest and earliest > start:
            start = earliest
            later.append(f"{label} from {start}")
        o, err = _run(dataclasses.replace(main.spec, params=params, start=start, end=main.end),
                      cfg, store, holdout_start)
        e = edge(o) if o else None
        if err:
            problems.append(f"{label} {err}")
        items.append(f"{label}: {_points(e)}")
        all_ok = all_ok and _ok(e)
    detail = ", ".join(items) + " points"
    for title, values in (("starts later", later), ("skipped", skipped), ("problems", problems)):
        if values:
            detail += f"; {title}: {', '.join(values)}"
    return _result(4, all_ok, detail)


def check_both_halves(main: RunOutcome, cfg: LabConfig, store, holdout_start: date) -> CheckResult:
    parts, all_ok = [], True
    for label, (start, end) in zip(("first half", "second half"), split_halves(_window_dates(main))):
        o, err = _run(dataclasses.replace(main.spec, start=start, end=end), cfg, store, holdout_start)
        e = edge(o) if o else None
        parts.append(f"{label} {err}" if err else f"{label} {_points(e)}")
        all_ok = all_ok and _ok(e)
    return _result(5, all_ok, ", ".join(parts) + " points")


def check_other_indexes(main: RunOutcome, cfg: LabConfig, store, holdout_start: date) -> CheckResult:
    others = other_indexes(cfg, main.spec.symbol)
    if not others:
        return _result(6, False, "no other index has test_from set in config/lab.toml")
    strategy = get_strategy(main.strategy_name, main.strategy_params)
    warm, needs_range = strategy.warmup_bars, getattr(strategy, "uses_range", False)
    items, wins, usable = [], 0, len(others)
    for inst in others:
        data = store.read(inst.symbol)
        if data.empty:
            items.append(f"{inst.symbol} no data")
            continue
        earliest = _earliest(data, warm)
        start = max(inst.test_from, earliest) if earliest else inst.test_from
        if needs_range and flat_share(data, start, main.end) > FLAT_SHARE_LIMIT:
            items.append(f"{inst.symbol} one price a day")
            usable -= 1
            continue
        o, err = _run(dataclasses.replace(main.spec, symbol=inst.symbol, start=start, end=main.end),
                      cfg, store, holdout_start)
        e = edge(o) if o else None
        wins += _ok(e)
        shorter = f" (to {o.end})" if o and o.end < main.end else ""
        items.append(f"{inst.symbol} {err}" if err else f"{inst.symbol} {_points(e)}{shorter}")
    if usable == 0:
        return _result(6, False, f"no other index has real daily highs and lows ({', '.join(items)})")
    return _result(6, majority(wins, usable), f"edge on {wins} of {usable} ({', '.join(items)})")


def run_checks(main: RunOutcome, cfg: LabConfig, store, holdout_start: date, variants: int,
               progress: Callable[[str], None] = lambda _: None) -> CheckReport:
    if main.spec.unlock_holdout:
        raise LabError("lab check never opens the hold-out; run the checks on a run that kept it locked.")
    c = cfg.checks
    required = required_share(c.base_share, variants)
    settings = {"seed": c.seed, "base_share": c.base_share, "random_runs": c.random_runs,
                "random_runs_used": runs_needed(c.random_runs, required), "required_share": required,
                "neighbour_step": c.neighbour_step, "block_months": c.block_months, "reshuffles": c.reshuffles,
                "variants_total": variants}
    results = (
        check_beats_buy_and_hold(main),
        check_random_timing(main, cfg, store, variants, np.random.default_rng(c.seed), progress),
        check_costs_doubled(main, cfg, store, holdout_start),
        check_nearby_settings(main, cfg, store, holdout_start),
        check_both_halves(main, cfg, store, holdout_start),
        check_other_indexes(main, cfg, store, holdout_start),
    )
    falls = [planned_worst_fall(r.equity.set_index("date")["equity"], c.block_months, c.reshuffles,
                                np.random.default_rng(c.seed)) for r in (main.strategy, main.benchmark)]
    return CheckReport(results, falls[0], falls[1], c.reshuffles, variants, settings)


def scorecard_lines(report: CheckReport) -> list[str]:
    lines = [f" {c.number} {c.name:<22} {'PASS' if c.passed else 'FAIL'}  {c.detail}" for c in report.results]
    fs, fb = report.planned_fall_strategy, report.planned_fall_benchmark
    if fs is None or fb is None:
        lines.append("   Worst fall to plan for:  not enough months to estimate")
    else:
        lines.append(f"   Worst fall to plan for:  strategy {pct(fs)}, buy-and-hold {pct(fb)} "
                     f"(95% of {report.reshuffles:,} resamples)")
    if report.verdict == "PASS":
        lines.append(f"Verdict: PASS (all {len(NAMES)} checks passed)")
    else:
        lines.append(f"Verdict: FAIL ({report.failed} of {len(NAMES)} checks failed)")
    return lines
