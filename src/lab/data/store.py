"""Local candle storage: one Parquet file per symbol, read through DuckDB."""
from __future__ import annotations

import os
import re
from datetime import date
from pathlib import Path

import duckdb
import pandas as pd

from lab.data.candles import check_candles, empty_candles


def slug(symbol: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", symbol.lower()).strip("_")


class Store:
    def __init__(self, root: Path):
        self.root = Path(root)

    def path_for(self, symbol: str) -> Path:
        return self.root / f"{slug(symbol)}.parquet"

    def read(self, symbol: str, start: date | None = None, end: date | None = None) -> pd.DataFrame:
        path = self.path_for(symbol)
        if not path.exists():
            return empty_candles()
        where, params = [], []
        if start is not None:
            where.append("date >= ?")
            params.append(pd.Timestamp(start).to_pydatetime())
        if end is not None:
            where.append("date <= ?")
            params.append(pd.Timestamp(end).to_pydatetime())
        sql = "SELECT * FROM read_parquet(?)"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY date"
        with duckdb.connect() as con:
            df = con.execute(sql, [str(path), *params]).df()
        if df.empty:
            return empty_candles()
        return check_candles(df)

    def write(self, symbol: str, df: pd.DataFrame) -> None:
        clean = check_candles(df)
        self.root.mkdir(parents=True, exist_ok=True)
        path = self.path_for(symbol)
        tmp = path.with_suffix(".parquet.tmp")
        clean.to_parquet(tmp, index=False)
        os.replace(tmp, path)

    def last_date(self, symbol: str) -> date | None:
        df = self.read(symbol)
        return None if df.empty else df["date"].iloc[-1].date()
