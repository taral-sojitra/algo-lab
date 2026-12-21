"""Random timing: the strategy's own trades (same count, same holding periods) placed at random dates."""
from __future__ import annotations

import math
from datetime import date

import numpy as np

from lab.engine.trade import Trade
from lab.strategy.schedule import ScheduleStrategy


def required_share(base_share: float, variants: int) -> float:
    """The share of random runs to beat; rises with every variant tried (1 - 0.05/variants at 95%)."""
    return 1 - (1 - base_share) / max(1, variants)


def runs_needed(random_runs: int, required: float) -> int:
    """Enough runs that at least 20 sit beyond the required share."""
    return max(random_runs, math.ceil(round(20 / (1 - required), 9)))


def beats_required(wins: int, count: int, required: float) -> bool:
    """The strategy counts as one of count + 1 runs (the usual Monte Carlo convention), and counts are compared
    rather than float shares, so a result exactly on the bar passes."""
    return wins >= math.ceil(required * (count + 1) - 1e-9)


def placements(n_bars: int, periods: list[int]) -> int:
    """How many different ways the trades (in a fixed order) fit in the window; 0 when they cannot."""
    k = len(periods)
    slack = (n_bars - 2) - sum(periods) - (k - 1)
    return math.comb(slack + k, k) if k and slack >= 0 else 0


def holding_periods(trades: list[Trade], window_dates: list[date]) -> list[int]:
    """Bars from entry fill to exit fill, at least 1 (a stop on the entry day counts as 1)."""
    index = {d: i for i, d in enumerate(window_dates)}
    return [max(1, index[t.exit_date] - index[t.entry_date]) for t in trades]


def random_schedules(n_bars: int, periods: list[int], count: int,
                     rng: np.random.Generator) -> list[list[tuple[int, int]]]:
    """Each schedule is a sorted list of (entry_bar, exit_bar) with 1 <= entry < exit <= n_bars - 1
    and each next entry at least one bar after the previous exit."""
    k = len(periods)
    slack = (n_bars - 2) - sum(periods) - (k - 1)
    if k == 0 or slack < 0:
        raise ValueError("trades too dense to place at random")
    out = []
    for _ in range(count):
        order = rng.permutation(periods)
        cuts = np.sort(rng.choice(slack + k, k, replace=False))
        gaps = np.diff(np.concatenate([[-1], cuts])) - 1            # k non-negative gaps before each trade
        schedule, cursor = [], 1
        for i, period in enumerate(order):
            entry = cursor + int(gaps[i])
            schedule.append((entry, entry + int(period)))
            cursor = entry + int(period) + 1
        out.append(schedule)
    return out


def schedule_strategy(schedule: list[tuple[int, int]], window_dates: list[date],
                      first_row: int | None = None) -> ScheduleStrategy:
    """Invested decisions on bars entry-1 .. exit-2, so fills happen at the opens of entry and exit.
    first_row: the candle-frame row of window_dates[0]; when given, decisions look up rows (faster)."""
    bars: set[int] = set()
    for entry, exit_ in schedule:
        bars.update(range(entry - 1, exit_ - 1))
    days = frozenset(window_dates[b] for b in bars)
    rows = frozenset(first_row + b for b in bars) if first_row is not None else None
    return ScheduleStrategy(days, rows)
