"""One round trip: in at a fill, out at a fill."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Literal

ExitReason = Literal["signal", "stop", "stop_gap", "end"]


@dataclass(frozen=True)
class Trade:
    entry_date: date
    entry_price: float
    entry_units: float
    buy_costs: float
    exit_date: date
    exit_price: float
    exit_units: float      # can be below entry_units: the index ETF expense drag shrinks holdings
    sell_costs: float
    slippage: float        # rupees lost to slippage on both fills
    exit_reason: ExitReason

    @property
    def cost_basis(self) -> float:
        return self.entry_price * self.entry_units + self.buy_costs

    @property
    def proceeds(self) -> float:
        return self.exit_price * self.exit_units - self.sell_costs

    @property
    def pnl(self) -> float:
        return self.proceeds - self.cost_basis

    @property
    def holding_days(self) -> int:
        return (self.exit_date - self.entry_date).days
