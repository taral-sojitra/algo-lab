"""Trend strategies from strategy batch 1 (pre-registered 21 Dec 2026). Defaults are fixed by the batch spec."""
from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

import pandas as pd

from lab.errors import LabError
from lab.strategy.base import Decision, ParamsMixin, Portfolio
from lab.strategy.indicators import ema, sma


class _FastSlow(ParamsMixin):
    def __post_init__(self):
        super().__post_init__()
        if self.fast >= self.slow:
            raise LabError(f"{self.name}: fast ({self.fast}) must be below slow ({self.slow})")


@dataclass(frozen=True)
class SmaCross(_FastSlow):
    """Hold while the fast moving average is above the slow one."""
    fast: int = 50
    slow: int = 200
    name: ClassVar[str] = "sma_cross"

    @property
    def warmup_bars(self) -> int:
        return self.slow

    def decide(self, history: pd.DataFrame, portfolio: Portfolio) -> Decision:
        c = history["close"].to_numpy()
        if len(c) < self.slow:
            return Decision(0.0)
        return Decision(1.0 if sma(c, self.fast) > sma(c, self.slow) else 0.0)


@dataclass(frozen=True)
class Tsmom(ParamsMixin):
    """Hold while today's close is above the close `lookback` trading days ago."""
    lookback: int = 252
    name: ClassVar[str] = "tsmom"

    @property
    def warmup_bars(self) -> int:
        return self.lookback + 1

    def decide(self, history: pd.DataFrame, portfolio: Portfolio) -> Decision:
        c = history["close"].to_numpy()
        if len(c) <= self.lookback:
            return Decision(0.0)
        return Decision(1.0 if c[-1] > c[-1 - self.lookback] else 0.0)


@dataclass(frozen=True)
class Macd(_FastSlow):
    """Hold while the MACD line (EMA fast - EMA slow) is above its signal EMA."""
    fast: int = 12
    slow: int = 26
    signal: int = 9
    name: ClassVar[str] = "macd"

    @property
    def warmup_bars(self) -> int:
        return 10 * (self.slow + self.signal)       # enough bars for the EMAs to forget their seed

    def decide(self, history: pd.DataFrame, portfolio: Portfolio) -> Decision:
        c = history["close"].to_numpy()
        if len(c) < self.warmup_bars:
            return Decision(0.0)
        tail = c[-self.warmup_bars:]
        line = ema(tail, self.fast) - ema(tail, self.slow)
        return Decision(1.0 if line[-1] > ema(line, self.signal)[-1] else 0.0)
