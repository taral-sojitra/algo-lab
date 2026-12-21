"""Replays a precomputed schedule. Used by `lab check` for random-timing runs; not offered as a strategy."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import ClassVar

import pandas as pd

from lab.strategy.base import Decision, Portfolio


@dataclass(frozen=True)
class ScheduleStrategy:
    invested_decision_days: frozenset[date]    # closes after which to be invested from the next open
    invested_rows: frozenset[int] | None = None  # the same days as row positions in the candle frame (faster)
    name: ClassVar[str] = "random_schedule"

    @property
    def params(self) -> dict:
        return {}

    @property
    def warmup_bars(self) -> int:
        return 1

    def decide(self, history: pd.DataFrame, portfolio: Portfolio) -> Decision:
        if self.invested_rows is not None:
            return Decision(1.0 if len(history) - 1 in self.invested_rows else 0.0)
        today = history["date"].iloc[-1].date()
        return Decision(1.0 if today in self.invested_decision_days else 0.0)
