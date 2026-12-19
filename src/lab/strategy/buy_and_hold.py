from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

import pandas as pd

from lab.strategy.base import Decision, ParamsMixin, Portfolio


@dataclass(frozen=True)
class BuyAndHold(ParamsMixin):
    """The benchmark: always fully invested. Not offered as a strategy to test."""
    name: ClassVar[str] = "buy_and_hold"

    @property
    def warmup_bars(self) -> int:
        return 1

    def decide(self, history: pd.DataFrame, portfolio: Portfolio) -> Decision:
        return Decision(1.0)
