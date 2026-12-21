"""Calendar strategies from strategy batch 1 (pre-registered 21 Dec 2026). Defaults are fixed by the batch spec.
Both decide for the next weekday after today (holidays ignored, so no future holiday list is needed)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

import numpy as np
import pandas as pd

from lab.errors import LabError
from lab.strategy.base import Decision, ParamsMixin, Portfolio


def _next_weekday(history: pd.DataFrame) -> np.datetime64:
    today = np.datetime64(history["date"].iloc[-1].date(), "D")
    return np.busday_offset(today + np.timedelta64(1, "D"), 0, roll="forward")   # Sat/Sun bars -> Monday


@dataclass(frozen=True)
class TurnOfMonth(ParamsMixin):
    """Hold on the last `before` weekdays of each month and the first `after` weekdays of the next."""
    before: int = 2
    after: int = 3
    name: ClassVar[str] = "turn_of_month"

    @property
    def warmup_bars(self) -> int:
        return 1

    def decide(self, history: pd.DataFrame, portfolio: Portfolio) -> Decision:
        day = _next_weekday(history)
        month_start = day.astype("datetime64[M]").astype("datetime64[D]")
        next_month = (day.astype("datetime64[M]") + np.timedelta64(1, "M")).astype("datetime64[D]")
        from_start = int(np.busday_count(month_start, day)) + 1      # 1 = first weekday of the month
        to_end = int(np.busday_count(day, next_month))               # 1 = last weekday of the month
        return Decision(1.0 if from_start <= self.after or to_end <= self.before else 0.0)


@dataclass(frozen=True)
class SellInMay(ParamsMixin):
    """Hold from in_from_month up to (not including) out_from_month; cash for the rest of the year."""
    out_from_month: int = 5
    in_from_month: int = 11
    name: ClassVar[str] = "sell_in_may"

    def __post_init__(self):
        super().__post_init__()
        if not (1 <= self.out_from_month <= 12 and 1 <= self.in_from_month <= 12):
            raise LabError(f"sell_in_may: months must be 1-12, got {self.out_from_month} and {self.in_from_month}")
        if self.out_from_month == self.in_from_month:
            raise LabError("sell_in_may: out_from_month and in_from_month must differ")

    @property
    def warmup_bars(self) -> int:
        return 1

    def decide(self, history: pd.DataFrame, portfolio: Portfolio) -> Decision:
        month = int(str(_next_weekday(history))[5:7])
        held = (month - self.in_from_month) % 12 < (self.out_from_month - self.in_from_month) % 12
        return Decision(1.0 if held else 0.0)
