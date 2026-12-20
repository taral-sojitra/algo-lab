"""Indian delivery trading costs (Zerodha), all rates from config/lab.toml."""
from __future__ import annotations

from dataclasses import dataclass

from lab.config import CostConfig


@dataclass(frozen=True)
class CostBreakdown:
    brokerage: float = 0.0
    stt: float = 0.0
    exchange: float = 0.0
    sebi: float = 0.0
    stamp: float = 0.0
    gst: float = 0.0
    dp: float = 0.0

    @property
    def total(self) -> float:
        return self.brokerage + self.stt + self.exchange + self.sebi + self.stamp + self.gst + self.dp


class CostModel:
    def __init__(self, cfg: CostConfig):
        self.cfg = cfg

    def _common(self, value: float) -> tuple[float, float, float, float]:
        c = self.cfg
        brokerage = c.brokerage_per_order_inr if value > 0 else 0.0
        exchange = value * c.exchange_txn_rate
        sebi = value * c.sebi_fee_rate
        gst = c.gst_rate * (brokerage + exchange + sebi)
        return brokerage, exchange, sebi, gst

    def buy(self, value: float) -> CostBreakdown:
        brokerage, exchange, sebi, gst = self._common(value)
        return CostBreakdown(brokerage, value * self.cfg.stt_buy_rate, exchange, sebi,
                             value * self.cfg.stamp_duty_buy_rate, gst, 0.0)

    def sell(self, value: float) -> CostBreakdown:
        brokerage, exchange, sebi, gst = self._common(value)
        dp = self.cfg.dp_charge_per_sell_inr if value > 0 else 0.0
        return CostBreakdown(brokerage, value * self.cfg.stt_sell_rate, exchange, sebi, 0.0, gst, dp)

    def buy_fill(self, price: float) -> float:
        return price * (1 + self.cfg.slippage_bps / 10_000)

    def sell_fill(self, price: float) -> float:
        return price * (1 - self.cfg.slippage_bps / 10_000)
