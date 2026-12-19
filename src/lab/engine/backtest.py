"""The day loop. Decisions at a close fill at the next open; nothing ever sees a later bar."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import pandas as pd

from lab.engine.costs import CostModel
from lab.engine.risk import check_exposure
from lab.engine.trade import Trade
from lab.errors import LabError
from lab.strategy.base import Decision, Portfolio


@dataclass(frozen=True)
class EngineSettings:
    capital: float
    cash_rate_annual: float
    expense_drag_annual: float
    dividend_yield_annual: float
    costs: CostModel


@dataclass(frozen=True)
class EngineResult:
    equity: pd.DataFrame        # date, cash, units, close, equity (marked to market) from the start bar
    trades: list[Trade]         # includes a hypothetical "end" exit at the last close if still invested
    final_value: float          # cash after that hypothetical exit, before tax
    costs_paid: float
    slippage_paid: float
    dividends: float


class _Book:
    def __init__(self, capital: float, costs: CostModel):
        self.cash = capital
        self.units = 0.0
        self.stop: float | None = None
        self.entry: dict | None = None
        self.costs = costs
        self.trades: list[Trade] = []
        self.costs_paid = 0.0
        self.slippage_paid = 0.0

    def buy_all(self, today: date, open_price: float, stop_distance: float | None) -> None:
        fill = self.costs.buy_fill(open_price)
        value = self.cash - self.costs.buy(self.cash).total
        if value <= 0:
            return
        buy_costs = self.costs.buy(value).total
        self.units = value / fill
        self.cash -= value + buy_costs
        slip = (fill - open_price) * self.units
        self.entry = {"date": today, "price": fill, "units": self.units, "costs": buy_costs, "slip": slip}
        self.stop = fill - stop_distance if stop_distance is not None else None
        self.costs_paid += buy_costs
        self.slippage_paid += slip

    def sell_all(self, today: date, reference_price: float, reason: str) -> None:
        fill = self.costs.sell_fill(reference_price)
        value = fill * self.units
        sell_costs = self.costs.sell(value).total
        slip = (reference_price - fill) * self.units
        self.cash += value - sell_costs
        e = self.entry
        self.trades.append(Trade(e["date"], e["price"], e["units"], e["costs"], today, fill, self.units,
                                 sell_costs, e["slip"] + slip, reason))
        self.costs_paid += sell_costs
        self.slippage_paid += slip
        self.units = 0.0
        self.stop = None
        self.entry = None


def run_engine(candles: pd.DataFrame, strategy, start: date, settings: EngineSettings) -> EngineResult:
    dates = [d.date() for d in candles["date"]]
    begin = next((i for i, d in enumerate(dates) if d >= start), None)
    if begin is None:
        raise LabError(f"No trading days on or after {start}")
    o = candles["open"].to_numpy()
    lo = candles["low"].to_numpy()
    c = candles["close"].to_numpy()
    n = len(dates)

    book = _Book(settings.capital, settings.costs)
    dividends = 0.0
    pending: Decision | None = None
    rows = []
    for t in range(begin, n):
        today = dates[t]
        if t > begin:
            days = (today - dates[t - 1]).days
            book.cash *= (1 + settings.cash_rate_annual) ** (days / 365)
            if book.units > 0:
                # Dividends are reinvested in the position (like a total-return index), so a
                # fully invested benchmark stays fully invested.
                rate = settings.dividend_yield_annual * days / 365
                dividends += book.units * c[t - 1] * rate
                book.units *= 1 + rate
                book.units *= (1 - settings.expense_drag_annual) ** (days / 365)

        if pending is not None:
            if pending.target_exposure == 1.0 and book.units == 0:
                book.buy_all(today, o[t], pending.stop_distance)
            elif pending.target_exposure == 0.0 and book.units > 0:
                book.sell_all(today, o[t], "signal")
            pending = None

        if book.units > 0 and book.stop is not None:
            if o[t] <= book.stop:
                book.sell_all(today, o[t], "stop_gap")
            elif lo[t] <= book.stop:
                book.sell_all(today, book.stop, "stop")

        rows.append((pd.Timestamp(today), book.cash, book.units, c[t], book.cash + book.units * c[t]))

        if t < n - 1:
            entry = book.entry or {}
            portfolio = Portfolio(book.cash, book.units, entry.get("price"), entry.get("date"))
            decision = strategy.decide(candles.iloc[: t + 1], portfolio)
            check_exposure(decision.target_exposure)
            pending = decision

    if book.units > 0:
        book.sell_all(dates[-1], c[-1], "end")

    equity = pd.DataFrame(rows, columns=["date", "cash", "units", "close", "equity"])
    equity["date"] = equity["date"].astype("datetime64[ns]")
    return EngineResult(equity, book.trades, book.cash, book.costs_paid, book.slippage_paid, dividends)
