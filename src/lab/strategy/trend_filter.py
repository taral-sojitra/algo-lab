from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

import pandas as pd

from lab.strategy.base import Decision, ParamsMixin, Portfolio


@dataclass(frozen=True)
class TrendFilter(ParamsMixin):
    """Hold the index while its close is above its moving average; otherwise hold cash."""
    sma_days: int = 200
    name: ClassVar[str] = "trend_filter"

    @property
    def warmup_bars(self) -> int:
        return self.sma_days

    def decide(self, history: pd.DataFrame, portfolio: Portfolio) -> Decision:
        closes = history["close"].to_numpy()
        if len(closes) < self.sma_days:
            return Decision(0.0)
        average = closes[-self.sma_days:].mean()
        return Decision(1.0 if closes[-1] > average else 0.0)
