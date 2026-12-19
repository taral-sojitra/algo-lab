from datetime import date
import pandas as pd
from lab.config import load_config
from lab.data.candles import check_candles
from lab.data.store import Store
from lab.data.synthetic import make_synthetic, write_synthetic_store
from tests.helpers import CONFIG


def test_deterministic_weekday_series_with_consistent_ohlc():
    a = make_synthetic(date(2020, 1, 1), date(2020, 12, 31), seed=7)
    assert a.equals(make_synthetic(date(2020, 1, 1), date(2020, 12, 31), seed=7))
    assert not a.equals(make_synthetic(date(2020, 1, 1), date(2020, 12, 31), seed=8))
    assert (a["date"].dt.day_of_week < 5).all() and len(a) == 262
    assert (a["low"] <= a[["open", "close"]].min(axis=1)).all()
    assert (a["high"] >= a[["open", "close"]].max(axis=1)).all()
    assert a["open"].iloc[0] == 10_000.0 and (a["volume"] == 0).all()
    check_candles(a)


def test_store_gets_every_configured_symbol_and_etf_has_volume(tmp_path):
    cfg = load_config(CONFIG)
    s = Store(tmp_path)
    assert write_synthetic_store(cfg, s, end=date(2024, 12, 31)) == [i.symbol for i in cfg.instruments]
    assert (s.read("NSE:NIFTYBEES")["volume"] > 0).all()
    assert s.read("NSE:NIFTY 50")["date"].iloc[0] == pd.Timestamp("1995-01-02")
