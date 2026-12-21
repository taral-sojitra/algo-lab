from __future__ import annotations

import dataclasses
from collections.abc import Mapping

from lab.errors import LabError
from lab.strategy.breakout import Breakout
from lab.strategy.calendar import SellInMay, TurnOfMonth
from lab.strategy.mean_reversion import Bollinger, DownDays, Ibs, NewLow, Rsi2
from lab.strategy.patterns import Engulfing, Hammer, InsideBar, MorningStar, ThreeSoldiers
from lab.strategy.trend import Macd, SmaCross, Tsmom
from lab.strategy.trend_filter import TrendFilter

STRATEGIES = {"breakout": Breakout, "trend_filter": TrendFilter,
              "sma_cross": SmaCross, "tsmom": Tsmom, "macd": Macd,
              "rsi2": Rsi2, "bollinger": Bollinger, "ibs": Ibs, "down_days": DownDays, "new_low": NewLow,
              "turn_of_month": TurnOfMonth, "sell_in_may": SellInMay,
              "engulfing": Engulfing, "hammer": Hammer, "morning_star": MorningStar,
              "three_soldiers": ThreeSoldiers, "inside_bar": InsideBar}


def get_strategy(name: str, params: Mapping[str, str | int | float]):
    cls = STRATEGIES.get(name)
    if cls is None:
        raise LabError(f"Unknown strategy {name!r}. Available: {', '.join(sorted(STRATEGIES))}")
    fields = {f.name: f for f in dataclasses.fields(cls)}
    kwargs = {}
    for key, value in params.items():
        if key not in fields:
            raise LabError(f"{name} has no setting {key!r}. Valid settings: {', '.join(fields)}")
        kind = type(fields[key].default)
        try:
            kwargs[key] = kind(value) if kind is not int else int(str(value))
        except ValueError as exc:
            raise LabError(f"{name}: {key} must be a {kind.__name__}, got {value!r}") from exc
    return cls(**kwargs)
