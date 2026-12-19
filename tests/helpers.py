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
