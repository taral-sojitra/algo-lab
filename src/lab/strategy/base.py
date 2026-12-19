"""The one strategy interface used by backtests now and paper/live trading later."""
from __future__ import annotations

import dataclasses
from dataclasses import dataclass
from datetime import date
from typing import ClassVar, Protocol

import pandas as pd

from lab.errors import LabError


@dataclass(frozen=True)
class Portfolio:
    cash: float
    units: float
    entry_price: float | None
    entry_date: date | None


@dataclass(frozen=True)
class Decision:
    target_exposure: float                 # 0.0 = all cash, 1.0 = fully invested (v1)
    stop_distance: float | None = None     # price distance below the fill; used only when opening


class Strategy(Protocol):
    name: ClassVar[str]

    @property
    def params(self) -> dict[str, int | float]: ...

    @property
    def warmup_bars(self) -> int: ...

    def decide(self, history: pd.DataFrame, portfolio: Portfolio) -> Decision:
        """history holds every bar up to and including today's close, never later ones."""
        ...


class ParamsMixin:
    @property
    def params(self) -> dict[str, int | float]:
        return dataclasses.asdict(self)

    def __post_init__(self):
        for key, value in dataclasses.asdict(self).items():
            if value <= 0:
                raise LabError(f"{self.name}: {key} must be positive, got {value}")
