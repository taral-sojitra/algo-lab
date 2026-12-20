"""The day loop. Decisions at a close fill at the next open; nothing ever sees a later bar."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date

import pandas as pd

from lab.config import TaxConfig
from lab.engine.costs import CostModel
from lab.engine.risk import check_exposure, check_stop_distance
from lab.engine.trade import Trade
from lab.errors import LabError
from lab.results.tax import estimate_tax, financial_year
from lab.strategy.base import Decision, Portfolio


@dataclass(frozen=True)
class EngineSettings:
    capital: float
    cash_rate_annual: float
    expense_drag_annual: float
    dividend_yield_annual: float
    costs: CostModel
    tax: TaxConfig | None = None    # when set, tax is set aside on gains and paid each April


@dataclass(frozen=True)
class EngineResult:
    equity: pd.DataFrame        # date, cash, units, close, equity (marked to market) from the start bar
    trades: list[Trade]         # includes a hypothetical "end" exit at the last close if still invested
    final_value: float          # cash after that exit and after all tax (when settings.tax is set)
    costs_paid: float
    slippage_paid: float
    dividends: float
    tax_paid: float = 0.0
    tax_by_fy: dict[str, float] = field(default_factory=dict)


class _Book:
    def __init__(self, capital: float, costs: CostModel, tax: TaxConfig | None):
        self.cash = capital
        self.units = 0.0
        self.stop: float | None = None
        self.entry: dict | None = None
        self.costs = costs
        self.trades: list[Trade] = []
        self.costs_paid = 0.0
        self.slippage_paid = 0.0
        self.tax = tax
        self.gains_tax_by_fy: dict[str, float] = {}
        self.interest_by_fy: dict[str, float] = defaultdict(float)
        self.tax_by_fy: dict[str, float] = {}      # tax actually paid, by financial year

    def _interest_tax(self, fy: str) -> float:
        return self.interest_by_fy.get(fy, 0.0) * self.tax.interest_tax_rate if self.tax else 0.0

    def _open_years(self) -> set[str]:
        return (set(self.gains_tax_by_fy) | set(self.interest_by_fy)) - set(self.tax_by_fy)

    @property
    def tax_reserve(self) -> float:
        """Tax owed for years not yet settled: kept as cash, never reinvested."""
        if not self.tax:
            return 0.0
        return sum(self.gains_tax_by_fy.get(fy, 0.0) + self._interest_tax(fy) for fy in self._open_years())

    def earn_interest(self, today: date, growth: float) -> None:
        interest = self.cash * (growth - 1)
        self.cash += interest
        if self.tax:
            self.interest_by_fy[financial_year(today)] += interest

    def settle_tax(self, before_fy: str | None) -> None:
        """Pay tax for every unsettled year before `before_fy` (all years when None)."""
        if not self.tax:
            return
        for fy in sorted(self._open_years()):
            if before_fy is None or fy < before_fy:
                amount = self.gains_tax_by_fy.get(fy, 0.0) + self._interest_tax(fy)
                self.cash -= amount
                self.tax_by_fy[fy] = amount

    def buy_all(self, today: date, open_price: float, stop_distance: float | None) -> None:
        fill = self.costs.buy_fill(open_price)
        available = self.cash - self.tax_reserve
        value = available - self.costs.buy(available).total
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
        if self.tax:
            self.gains_tax_by_fy = estimate_tax(self.trades, self.tax).by_fy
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

    book = _Book(settings.capital, settings.costs, settings.tax)
    dividends = 0.0
    pending: Decision | None = None
    rows = []
    for t in range(begin, n):
        today = dates[t]
        if t > begin:
            days = (today - dates[t - 1]).days
            book.earn_interest(today, (1 + settings.cash_rate_annual) ** (days / 365))
            if book.units > 0:
                # Dividends are reinvested in the position (like a total-return index), so a
                # fully invested benchmark stays fully invested.
                rate = settings.dividend_yield_annual * days / 365
                dividends += book.units * c[t - 1] * rate
                book.units *= 1 + rate
                book.units *= (1 - settings.expense_drag_annual) ** (days / 365)
            if financial_year(today) != financial_year(dates[t - 1]):
                book.settle_tax(before_fy=financial_year(today))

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
            check_stop_distance(decision.stop_distance)
            pending = decision

    if book.units > 0:
        book.sell_all(dates[-1], c[-1], "end")
    book.settle_tax(before_fy=None)

    equity = pd.DataFrame(rows, columns=["date", "cash", "units", "close", "equity"])
    equity["date"] = equity["date"].astype("datetime64[ns]")
    return EngineResult(equity, book.trades, book.cash, book.costs_paid, book.slippage_paid, dividends,
                        sum(book.tax_by_fy.values()), dict(book.tax_by_fy))
