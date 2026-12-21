"""Daily candles from Kite Connect. Only instruments() and historical_data() are called here."""
from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime, time
from pathlib import Path
from typing import Protocol

import pandas as pd
import requests
from kiteconnect import KiteConnect
from kiteconnect import exceptions as kx

from lab.data.candles import check_candles, empty_candles
from lab.data.kite_session import IST, load_session
from lab.errors import LabError, SessionExpiredError, TransientSourceError


class HistoricalSource(Protocol):
    def fetch(self, symbol: str, start: date, end: date) -> pd.DataFrame: ...


class KiteSource:
    def __init__(self, client):
        self.client = client
        self._tokens: dict[str, dict[str, int]] = {}
        self.merged_days: list[tuple[str, date]] = []   # days Kite sent as more than one record

    def resolve_token(self, symbol: str) -> int:
        if ":" not in symbol:
            raise LabError(f"Symbol {symbol!r} must look like EXCHANGE:TRADINGSYMBOL, e.g. NSE:NIFTY 50")
        exchange, tradingsymbol = symbol.split(":", 1)
        if exchange not in self._tokens:
            rows = self._call(lambda: self.client.instruments(exchange))
            self._tokens[exchange] = {r["tradingsymbol"]: int(r["instrument_token"]) for r in rows}
        token = self._tokens[exchange].get(tradingsymbol)
        if token is None:
            raise LabError(f"Kite has no instrument {symbol}. Check the symbol in config/lab.toml.")
        return token

    def fetch(self, symbol: str, start: date, end: date) -> pd.DataFrame:
        token = self.resolve_token(symbol)
        # Kite documents from/to as "yyyy-mm-dd hh:mm:ss"; the client only formats datetime objects.
        rows = self._call(lambda: self.client.historical_data(
            token, datetime.combine(start, time(0, 0, 0)), datetime.combine(end, time(23, 59, 59)), "day"))
        if not rows:
            return empty_candles()
        df = pd.DataFrame(rows)
        dates = pd.to_datetime(df["date"])
        if dates.dt.tz is not None:
            dates = dates.dt.tz_convert(IST).dt.tz_localize(None)
        df["date"] = dates.dt.normalize()
        if "volume" not in df:
            df["volume"] = 0
        return check_candles(self._one_row_per_day(symbol, df))

    def _one_row_per_day(self, symbol: str, df: pd.DataFrame) -> pd.DataFrame:
        """Kite occasionally sends a day twice. Exact repeats are dropped; pieces of one day are
        combined into a single daily candle (first open, highest high, lowest low, last close)."""
        df = df.drop_duplicates(subset=["date", "open", "high", "low", "close", "volume"])
        repeated = df["date"][df["date"].duplicated()].unique()
        if len(repeated) == 0:
            return df
        self.merged_days += [(symbol, d.date()) for d in pd.to_datetime(repeated)]
        return (df.groupby("date", sort=True, as_index=False)
                  .agg(open=("open", "first"), high=("high", "max"), low=("low", "min"),
                       close=("close", "last"), volume=("volume", "sum")))

    @staticmethod
    def _call(fn):
        try:
            return fn()
        except kx.TokenException as exc:
            raise SessionExpiredError("Kite session expired or missing: run `lab login`") from exc
        except (kx.NetworkException, kx.DataException,
                requests.exceptions.ConnectionError, requests.exceptions.Timeout) as exc:
            raise TransientSourceError(f"Temporary Kite error: {type(exc).__name__}") from exc
        except kx.KiteException as exc:
            if getattr(exc, "code", None) == 429 or 500 <= getattr(exc, "code", 0) < 600:
                # Too many requests, or a server-side failure: worth retrying whatever error type it carries.
                raise TransientSourceError(f"Temporary Kite error: {type(exc).__name__} (HTTP {exc.code})") from exc
            raise LabError(f"Kite refused the request ({type(exc).__name__}: {exc}). Check that your Kite "
                           "Connect plan includes historical data and that the symbol is right.") from exc


def make_kite_client(env: Mapping[str, str], session_path: Path, now: datetime) -> KiteConnect:
    api_key = env.get("KITE_API_KEY")
    if not api_key:
        raise LabError("Set the KITE_API_KEY and KITE_API_SECRET environment variables first (never paste them into chats or commit them).")
    token = load_session(session_path, now)
    if token is None:
        raise LabError("No valid Kite session for today: run `lab login`.")
    client = KiteConnect(api_key=api_key)
    client.set_access_token(token)
    return client
