"""Small indicator helpers on numpy arrays of closes. Callers pass a bounded tail of history."""
from __future__ import annotations

import numpy as np
import pandas as pd


def sma(values: np.ndarray, n: int) -> float:
    return float(np.mean(values[-n:]))


def ema(values: np.ndarray, span: int) -> np.ndarray:
    """Exponential moving average with alpha 2/(span+1), seeded with the first value (the plain recursion)."""
    return pd.Series(np.asarray(values, dtype=float)).ewm(span=span, adjust=False).mean().to_numpy()


def rsi(values: np.ndarray, period: int) -> float:
    """Wilder's RSI of the last value: seeded with the simple average of the first `period` changes."""
    changes = np.diff(np.asarray(values, dtype=float))
    if len(changes) < period:
        return 50.0
    gains, losses = np.clip(changes, 0, None), np.clip(-changes, 0, None)
    avg_gain, avg_loss = gains[:period].mean(), losses[:period].mean()
    for g, l in zip(gains[period:], losses[period:]):
        avg_gain = (avg_gain * (period - 1) + g) / period
        avg_loss = (avg_loss * (period - 1) + l) / period
    if avg_loss == 0:
        return 100.0 if avg_gain > 0 else 50.0
    return float(100 - 100 / (1 + avg_gain / avg_loss))
