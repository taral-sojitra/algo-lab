"""Chunked, rate-limited, resumable download of daily candles into the local store."""
from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import date, datetime, time as clock_time, timedelta

import pandas as pd

from lab.config import DataConfig, LabConfig
from lab.data.candles import check_candles
from lab.errors import LabError, SessionExpiredError, TransientSourceError

_RETRY_SLEEPS = (1.0, 2.0)  # between attempts 1-2 and 2-3
CANDLE_FINAL_AFTER = clock_time(16, 0)   # IST: market closes 15:30; today's candle is final after this


def last_complete_day(now: datetime) -> date:
    """The latest date whose daily candle is final, so an update never stores a half-formed candle."""
    from lab.data.kite_session import IST
    local = now.astimezone(IST)
    return local.date() if local.time() >= CANDLE_FINAL_AFTER else local.date() - timedelta(days=1)


class RateLimiter:
    def __init__(self, per_second: float, clock=time.monotonic, sleep=time.sleep):
        self.interval = 1.0 / per_second
        self.clock = clock
        self.sleep = sleep
        self._last: float | None = None

    def wait(self) -> None:
        now = self.clock()
        if self._last is not None:
            pause = self._last + self.interval - now
            if pause > 0:
                self.sleep(pause)
                now = self.clock()
        self._last = now


@dataclass(frozen=True)
class UpdateResult:
    symbol: str
    rows_added: int
    first: date | None
    last: date | None
    readjusted: bool
    error: str | None = None       # set when this symbol failed; the others still ran


def chunk_ranges(start: date, end: date, max_days: int) -> list[tuple[date, date]]:
    out = []
    cur = start
    while cur <= end:
        stop = min(cur + timedelta(days=max_days - 1), end)
        out.append((cur, stop))
        cur = stop + timedelta(days=1)
    return out


def _fetch_with_retry(source, symbol, start, end, sleep) -> pd.DataFrame:
    for attempt in range(len(_RETRY_SLEEPS) + 1):
        try:
            return source.fetch(symbol, start, end)
        except TransientSourceError:
            if attempt == len(_RETRY_SLEEPS):
                raise
            sleep(_RETRY_SLEEPS[attempt])
    raise AssertionError("unreachable")


def _merge(current: pd.DataFrame, new: pd.DataFrame) -> pd.DataFrame:
    if current.empty:
        return check_candles(new)
    if new.empty:
        return current
    kept = current[~current["date"].isin(new["date"])]
    return check_candles(pd.concat([kept, new], ignore_index=True))


def _readjusted(current: pd.DataFrame, new: pd.DataFrame, tolerance: float) -> bool:
    shared = current.merge(new, on="date", suffixes=("_old", "_new"))
    if shared.empty:
        return False
    ratio = shared["close_new"] / shared["close_old"] - 1
    return bool((ratio.abs() > tolerance).any())


def _oldest_rows_changed(source, symbol: str, current: pd.DataFrame, data_cfg: DataConfig,
                         limiter: RateLimiter, sleep) -> bool:
    """Kite can adjust old prices weeks after a corporate action; re-check the oldest stored rows too."""
    first = current["date"].iloc[0].date()
    limiter.wait()
    oldest = _fetch_with_retry(source, symbol, first, first + timedelta(days=data_cfg.overlap_days), sleep)
    return _readjusted(current, oldest, data_cfg.readjust_tolerance)


def update_symbol(source, store, symbol: str, *, history_start: date, today: date, data_cfg: DataConfig,
                  limiter: RateLimiter, sleep=time.sleep) -> UpdateResult:
    current = store.read(symbol)
    initial_rows = len(current)
    incremental = not current.empty
    fetch_start = (current["date"].iloc[-1].date() - timedelta(days=data_cfg.overlap_days)
                   if incremental else history_start)
    chunks = chunk_ranges(fetch_start, today, data_cfg.max_days_per_request)
    readjusted = False
    check_overlap = incremental
    i = 0
    while i < len(chunks):
        start, end = chunks[i]
        limiter.wait()
        new = _fetch_with_retry(source, symbol, start, end, sleep)
        if check_overlap and not new.empty:
            check_overlap = False
            if (_readjusted(current, new, data_cfg.readjust_tolerance)
                    or _oldest_rows_changed(source, symbol, current, data_cfg, limiter, sleep)):
                # Kite re-adjusted past prices (e.g. a split): throw the old series away and start over.
                readjusted = True
                current = current.iloc[0:0]
                chunks = chunk_ranges(history_start, today, data_cfg.max_days_per_request)
                i = 0
                continue
        current = _merge(current, new)
        if not current.empty:
            store.write(symbol, current)
        i += 1
    first = current["date"].iloc[0].date() if not current.empty else None
    last = current["date"].iloc[-1].date() if not current.empty else None
    return UpdateResult(symbol, len(current) - initial_rows, first, last, readjusted)


def update_all(source, store, cfg: LabConfig, today: date, limiter: RateLimiter,
               symbols: list[str] | None = None) -> list[UpdateResult]:
    """Update each symbol; a problem with one symbol doesn't stop the rest. An expired session does,
    because every later request would fail too."""
    chosen = [cfg.instrument(s).symbol for s in symbols] if symbols else [i.symbol for i in cfg.instruments]
    results = []
    for symbol in chosen:
        try:
            results.append(update_symbol(source, store, symbol, history_start=cfg.data.history_start,
                                         today=today, data_cfg=cfg.data, limiter=limiter))
        except SessionExpiredError:
            raise
        except LabError as exc:
            stored = store.read(symbol)
            first = stored["date"].iloc[0].date() if not stored.empty else None
            last = stored["date"].iloc[-1].date() if not stored.empty else None
            results.append(UpdateResult(symbol, 0, first, last, False, str(exc)))
    return results
