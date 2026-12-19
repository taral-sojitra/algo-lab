"""Shared test utilities."""
from pathlib import Path

import pandas as pd

CONFIG = Path(__file__).parents[1] / "config" / "lab.toml"


def candles(rows, volume: int = 0) -> pd.DataFrame:
    """rows of (date, open, high, low, close) -> a candle frame."""
    df = pd.DataFrame(rows, columns=["date", "open", "high", "low", "close"])
    df["date"] = pd.to_datetime(df["date"])
    df[["open", "high", "low", "close"]] = df[["open", "high", "low", "close"]].astype("float64")
    df["volume"] = volume
    return df


class FakeSource:
    """A HistoricalSource over a fixed series; can fail on chosen (1-based) call numbers."""

    def __init__(self, series: pd.DataFrame, fail_on_call=None):
        self.series = series
        self.fail_on_call = dict(fail_on_call or {})
        self.calls = []

    def fetch(self, symbol, start, end):
        self.calls.append((start, end))
        exc = self.fail_on_call.get(len(self.calls))
        if exc is not None:
            raise exc
        mask = (self.series["date"] >= pd.Timestamp(start)) & (self.series["date"] <= pd.Timestamp(end))
        return self.series[mask].reset_index(drop=True)


def etf_costs():
    """The ETF delivery cost rates pinned in the plan (fixed here so config edits don't move tests)."""
    from lab.config import CostConfig
    return CostConfig(verified=False, brokerage_per_order_inr=0.0, stt_buy_rate=0.0, stt_sell_rate=0.00001,
                      exchange_txn_rate=0.0000322, sebi_fee_rate=0.000001, stamp_duty_buy_rate=0.00015,
                      gst_rate=0.18, dp_charge_per_sell_inr=15.34, slippage_bps=5)


def zero_costs():
    from lab.config import CostConfig
    return CostConfig(verified=True, brokerage_per_order_inr=0.0, stt_buy_rate=0.0, stt_sell_rate=0.0,
                      exchange_txn_rate=0.0, sebi_fee_rate=0.0, stamp_duty_buy_rate=0.0, gst_rate=0.0,
                      dp_charge_per_sell_inr=0.0, slippage_bps=0)


def simple_tax(stcg=0.2, ltcg=0.125, exemption=0.0, cess=0.0, interest=0.3):
    from lab.config import TaxConfig
    return TaxConfig(verified=True, stcg_rate=stcg, ltcg_rate=ltcg, ltcg_exemption_inr_per_fy=exemption,
                     cess_rate=cess, long_term_after_days=365, interest_tax_rate=interest)
