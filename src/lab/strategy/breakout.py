from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

import numpy as np
import pandas as pd

from lab.strategy.base import Decision, ParamsMixin, Portfolio


@dataclass(frozen=True)
class Breakout(ParamsMixin):
    """Buy a close at a new entry_days high; sell a close at a new exit_days low or at the ATR stop."""
    entry_days: int = 55
    exit_days: int = 20
    atr_days: int = 20
    atr_mult: float = 2.0
    name: ClassVar[str] = "breakout"

    @property
    def warmup_bars(self) -> int:
        return max(self.entry_days, self.exit_days, self.atr_days) + 1

    def decide(self, history: pd.DataFrame, portfolio: Portfolio) -> Decision:
        if len(history) < self.warmup_bars:
            return Decision(0.0)
        c = history["close"].to_numpy()
        if portfolio.units > 0:
            prior = c[-self.exit_days - 1:-1]
            return Decision(0.0) if c[-1] < prior.min() else Decision(1.0)
        prior = c[-self.entry_days - 1:-1]
        if c[-1] > prior.max():
            return Decision(1.0, self.atr_mult * self._atr(history))
        return Decision(0.0)

    def _atr(self, history: pd.DataFrame) -> float:
        h = history["high"].to_numpy()
        l = history["low"].to_numpy()
        prev_c = np.concatenate([[np.nan], history["close"].to_numpy()[:-1]])
        tr = np.fmax(h - l, np.fmax(np.abs(h - prev_c), np.abs(l - prev_c)))
        return float(tr[-self.atr_days:].mean())
