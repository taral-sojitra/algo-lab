"""Made-up price series for building and testing the lab before real data is available."""
from __future__ import annotations

import hashlib
from datetime import date

import numpy as np
import pandas as pd

from lab.config import LabConfig
from lab.data.candles import check_candles


def make_synthetic(start: date, end: date, seed: int, start_price: float = 10_000.0,
                   annual_drift: float = 0.10, annual_vol: float = 0.18, gap_prob: float = 0.01,
                   gap_size: float = 0.04, volume: bool = False) -> pd.DataFrame:
    dates = pd.bdate_range(start, end)
    n = len(dates)
    rng = np.random.default_rng(seed)
    daily_vol = annual_vol / np.sqrt(252)
    body = rng.normal(annual_drift / 252, daily_vol, n)            # open -> close
    overnight = rng.normal(0.0, daily_vol / 4, n)                  # close -> next open
    gaps = rng.random(n) < gap_prob
    overnight = np.where(gaps, rng.choice([-gap_size, gap_size], n), overnight)
    wick_up = np.abs(rng.normal(0.0, daily_vol / 2, n))
    wick_down = np.abs(rng.normal(0.0, daily_vol / 2, n))

    opens = np.empty(n)
    closes = np.empty(n)
    prev_close = start_price
    for i in range(n):
        opens[i] = start_price if i == 0 else prev_close * np.exp(overnight[i])
        closes[i] = opens[i] * np.exp(body[i])
        prev_close = closes[i]
    highs = np.maximum(opens, closes) * (1 + wick_up)
    lows = np.minimum(opens, closes) * (1 - wick_down)
    vols = rng.integers(10_000, 1_000_000, n) if volume else np.zeros(n, dtype="int64")
    return check_candles(pd.DataFrame({"date": dates, "open": opens, "high": highs, "low": lows,
                                       "close": closes, "volume": vols}))


def write_synthetic_store(cfg: LabConfig, store, end: date) -> list[str]:
    written = []
    for inst in cfg.instruments:
        seed = int(hashlib.sha256(inst.symbol.encode()).hexdigest()[:8], 16)
        etf = inst.kind == "etf"
        df = make_synthetic(cfg.data.history_start, end, seed=seed,
                            start_price=100.0 if etf else 10_000.0, volume=etf)
        store.write(inst.symbol, df)
        written.append(inst.symbol)
    return written
