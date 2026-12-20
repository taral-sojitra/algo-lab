"""The one candle frame shape used everywhere in the lab."""
from __future__ import annotations

import pandas as pd

from lab.errors import LabError

CANDLE_COLUMNS = ["date", "open", "high", "low", "close", "volume"]
PRICE_COLUMNS = ["open", "high", "low", "close"]


def empty_candles() -> pd.DataFrame:
    return pd.DataFrame({
        "date": pd.Series([], dtype="datetime64[ns]"),
        **{c: pd.Series([], dtype="float64") for c in PRICE_COLUMNS},
        "volume": pd.Series([], dtype="int64"),
    })


def check_candles(df: pd.DataFrame) -> pd.DataFrame:
    """Return a normalised copy: column order, dtypes, sorted by date, fresh index."""
    missing = [c for c in CANDLE_COLUMNS if c not in df.columns]
    if missing:
        raise LabError(f"Candle data is missing column(s): {', '.join(missing)} (missing column)")
    out = df[CANDLE_COLUMNS].copy()
    out["date"] = pd.to_datetime(out["date"]).astype("datetime64[ns]")
    if out[PRICE_COLUMNS + ["date"]].isna().any().any():
        raise LabError("Candle data has missing values in date or price columns")
    out[PRICE_COLUMNS] = out[PRICE_COLUMNS].astype("float64")
    out["volume"] = out["volume"].fillna(0).astype("int64")
    dup = out["date"][out["date"].duplicated()]
    if not dup.empty:
        raise LabError(f"Candle data has a duplicate date: {dup.iloc[0].date()}")
    return out.sort_values("date", kind="stable").reset_index(drop=True)
