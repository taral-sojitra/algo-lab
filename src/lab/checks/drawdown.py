"""Worst fall to plan for: monthly returns resampled in blocks, the 5th-percentile worst fall."""
from __future__ import annotations

import numpy as np
import pandas as pd


def _worst_fall(returns: np.ndarray) -> float:
    path = np.concatenate([[1.0], np.cumprod(1 + returns)])
    return float((path / np.maximum.accumulate(path) - 1).min())


def planned_worst_fall(equity: pd.Series, block_months: int, reshuffles: int,
                       rng: np.random.Generator) -> float | None:
    """A worst fall that 95% of block-resampled histories stay above (negative, or 0.0), and never milder
    than the worst fall that actually happened (monthly resampling cannot see falls inside a month).
    None when there are fewer than 2 x block_months monthly returns."""
    month_ends = equity.resample("ME").last().dropna()
    returns = month_ends.pct_change().dropna().to_numpy()
    n = len(returns)
    if n < 2 * block_months:
        return None
    blocks = -(-n // block_months)
    falls = np.empty(reshuffles)
    for i in range(reshuffles):
        starts = rng.integers(0, n, blocks)
        idx = (starts[:, None] + np.arange(block_months)[None, :]).ravel()[:n] % n
        falls[i] = _worst_fall(returns[idx])
    actual = float((equity / equity.cummax() - 1).min())        # never plan for less than what already happened
    return min(0.0, float(np.percentile(falls, 5)), actual)
