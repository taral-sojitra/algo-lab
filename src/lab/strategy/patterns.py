"""Candlestick strategies from strategy batch 1 (pre-registered 21 Dec 2026). Defaults are fixed by the batch spec.
Each buys on its pattern when in cash and sells at the open `hold` trading days after the buy fill.
They read each day's open, high and low, so they need real daily ranges (uses_range)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import ClassVar

import numpy as np
import pandas as pd

from lab.strategy.base import Decision, ParamsMixin, Portfolio


def bars_held(history: pd.DataFrame, entry_date: date) -> int:
    """Trading bars from the entry fill bar to today. If the entry day is missing, count from the last day before it."""
    dates = history["date"].to_numpy()
    entry = int(np.searchsorted(dates, np.datetime64(entry_date, "ns"), side="right")) - 1
    return len(dates) - 1 - entry


class _HoldPattern(ParamsMixin):
    uses_range: ClassVar[bool] = True
    bars_needed: ClassVar[int] = 3

    @property
    def warmup_bars(self) -> int:
        return self.bars_needed

    def decide(self, history: pd.DataFrame, portfolio: Portfolio) -> Decision:
        if portfolio.units > 0:
            if portfolio.entry_date is None:
                return Decision(0.0)
            return Decision(0.0 if bars_held(history, portfolio.entry_date) >= self.hold - 1 else 1.0)
        if len(history) < self.bars_needed:
            return Decision(0.0)
        k = self.bars_needed
        bars = np.column_stack([history[col].to_numpy()[-k:] for col in ("open", "high", "low", "close")])
        return Decision(1.0 if self._signal(bars) else 0.0)

    def _signal(self, bars: np.ndarray) -> bool:      # rows of (open, high, low, close), oldest first
        raise NotImplementedError


@dataclass(frozen=True)
class Engulfing(_HoldPattern):
    """Yesterday down; today up, opening at or below yesterday's close and closing at or above yesterday's open."""
    hold: int = 10
    name: ClassVar[str] = "engulfing"
    bars_needed: ClassVar[int] = 2

    def _signal(self, bars: np.ndarray) -> bool:
        (o1, _, _, c1), (o2, _, _, c2) = bars
        return c1 < o1 and c2 > o2 and o2 <= c1 and c2 >= o1


@dataclass(frozen=True)
class Hammer(_HoldPattern):
    """After a fall over `trend` days: lower shadow at least twice the body, upper shadow no bigger than the body."""
    trend: int = 5
    hold: int = 10
    name: ClassVar[str] = "hammer"

    @property
    def bars_needed(self) -> int:          # today plus `trend` earlier closes
        return self.trend + 1

    def _signal(self, bars: np.ndarray) -> bool:
        o, h, l, c = bars[-1]
        body = abs(c - o)
        return (c < bars[0][3] and body > 0 and min(o, c) - l >= 2 * body and h - max(o, c) <= body)


@dataclass(frozen=True)
class MorningStar(_HoldPattern):
    """Day 1 down with body >= half its range; day 2 body <= a third of day 1's; day 3 up, closing above day 1's mid-body."""
    hold: int = 10
    name: ClassVar[str] = "morning_star"

    def _signal(self, bars: np.ndarray) -> bool:
        (o1, h1, l1, c1), (o2, _, _, c2), (o3, _, _, c3) = bars
        body1 = o1 - c1
        return (body1 > 0 and body1 >= (h1 - l1) / 2 and abs(c2 - o2) <= body1 / 3
                and c3 > o3 and c3 > (o1 + c1) / 2)


@dataclass(frozen=True)
class ThreeSoldiers(_HoldPattern):
    """Three up days, each closing higher and opening inside the previous day's body."""
    hold: int = 10
    name: ClassVar[str] = "three_soldiers"

    def _signal(self, bars: np.ndarray) -> bool:
        (o1, _, _, c1), (o2, _, _, c2), (o3, _, _, c3) = bars
        return (c1 > o1 and c2 > o2 and c3 > o3 and c2 > c1 and c3 > c2
                and o1 <= o2 <= c1 and o2 <= o3 <= c2)


@dataclass(frozen=True)
class InsideBar(_HoldPattern):
    """Yesterday's range inside the day before's; today closes above the day before's high."""
    hold: int = 10
    name: ClassVar[str] = "inside_bar"

    def _signal(self, bars: np.ndarray) -> bool:
        (_, h1, l1, _), (_, h2, l2, _), (_, _, _, c3) = bars
        return h2 < h1 and l2 > l1 and c3 > h1
