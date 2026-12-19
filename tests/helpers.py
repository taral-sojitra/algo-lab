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
