"""Mean-reversion strategies from strategy batch 1 (pre-registered 21 Dec 2026). Defaults are fixed by the batch spec.
Each buys on its entry rule when in cash, sells on its exit rule when invested, and otherwise keeps its position."""
from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

import numpy as np
import pandas as pd

from lab.errors import LabError
from lab.strategy.base import Decision, ParamsMixin, Portfolio
from lab.strategy.indicators import rsi, sma

_RSI_WINDOW = 100     # closes read for RSI; Wilder smoothing has forgotten its seed long before that


def _keep_or(invested: bool, enter: bool, leave: bool) -> Decision:
    if invested:
        return Decision(0.0 if leave else 1.0)
    return Decision(1.0 if enter else 0.0)


@dataclass(frozen=True)
class Rsi2(ParamsMixin):
    """Buy when RSI(period) < entry and the close is above SMA(trend); sell when the close is above SMA(exit_sma)."""
    period: int = 2
    entry: float = 10.0
    trend: int = 200
    exit_sma: int = 5
    name: ClassVar[str] = "rsi2"

    @property
    def rsi_window(self) -> int:
        """Closes read for RSI: long enough for Wilder smoothing to forget its seed."""
        return max(_RSI_WINDOW, 10 * self.period)

    @property
    def warmup_bars(self) -> int:
        return max(self.trend, self.exit_sma, self.rsi_window)

    def decide(self, history: pd.DataFrame, portfolio: Portfolio) -> Decision:
        c = history["close"].to_numpy()
        if len(c) < self.warmup_bars:
            return Decision(0.0)
        if portfolio.units > 0:
            return _keep_or(True, False, c[-1] > sma(c, self.exit_sma))
        enter = rsi(c[-self.rsi_window:], self.period) < self.entry and c[-1] > sma(c, self.trend)
        return _keep_or(False, enter, False)


@dataclass(frozen=True)
class Bollinger(ParamsMixin):
    """Buy below SMA(n) - k standard deviations (population); sell above SMA(n)."""
    n: int = 20
    k: float = 2.0
    name: ClassVar[str] = "bollinger"

    @property
    def warmup_bars(self) -> int:
        return self.n

    def decide(self, history: pd.DataFrame, portfolio: Portfolio) -> Decision:
        c = history["close"].to_numpy()
        if len(c) < self.n:
            return Decision(0.0)
        tail = c[-self.n:]
        mid = tail.mean()
        return _keep_or(portfolio.units > 0, c[-1] < mid - self.k * tail.std(), c[-1] > mid)


@dataclass(frozen=True)
class Ibs(ParamsMixin):
    """Internal bar strength (C - L) / (H - L), 0.5 when H = L. Buy below entry; sell above exit."""
    entry: float = 0.2
    exit: float = 0.8
    name: ClassVar[str] = "ibs"
    uses_range: ClassVar[bool] = True

    def __post_init__(self):
        super().__post_init__()
        if not self.entry < self.exit <= 1:
            raise LabError(f"ibs: need entry < exit <= 1, got entry {self.entry}, exit {self.exit}")

    @property
    def warmup_bars(self) -> int:
        return 1

    def decide(self, history: pd.DataFrame, portfolio: Portfolio) -> Decision:
        high, low, close = (history[col].to_numpy()[-1] for col in ("high", "low", "close"))
        span = high - low
        ibs = 0.5 if span <= 0 else (close - low) / span
        return _keep_or(portfolio.units > 0, ibs < self.entry, ibs > self.exit)


@dataclass(frozen=True)
class DownDays(ParamsMixin):
    """Buy after `days` closes in a row, each below the one before; sell at the first close above the previous one."""
    days: int = 3
    name: ClassVar[str] = "down_days"

    @property
    def warmup_bars(self) -> int:
        return self.days + 1

    def decide(self, history: pd.DataFrame, portfolio: Portfolio) -> Decision:
        c = history["close"].to_numpy()
        if len(c) < self.days + 1:
            return Decision(0.0)
        tail = c[-self.days - 1:]
        return _keep_or(portfolio.units > 0, bool(np.all(np.diff(tail) < 0)), c[-1] > c[-2])


@dataclass(frozen=True)
class NewLow(ParamsMixin):
    """Buy at a close below the lowest of the previous `days` closes; sell above the highest of the previous `days`."""
    days: int = 5
    name: ClassVar[str] = "new_low"

    @property
    def warmup_bars(self) -> int:
        return self.days + 1

    def decide(self, history: pd.DataFrame, portfolio: Portfolio) -> Decision:
        c = history["close"].to_numpy()
        if len(c) < self.days + 1:
            return Decision(0.0)
        prior = c[-self.days - 1:-1]
        return _keep_or(portfolio.units > 0, c[-1] < prior.min(), c[-1] > prior.max())
