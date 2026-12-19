from datetime import date
import pandas as pd
from lab.data.store import Store
from lab.data.candles import check_candles
from tests.helpers import candles

DF = candles([("2024-01-01", 1, 2, 0.5, 1.5), ("2024-01-02", 1.5, 2, 1, 1.8)])


def test_round_trip_uses_slug(tmp_path):
    s = Store(tmp_path)
    s.write("NSE:NIFTY 50", DF)
    assert (tmp_path / "nse_nifty_50.parquet").exists()
    pd.testing.assert_frame_equal(s.read("NSE:NIFTY 50"), check_candles(DF))


def test_read_bounds_are_inclusive(tmp_path):
    s = Store(tmp_path)
    s.write("X", DF)
    assert len(s.read("X", start=date(2024, 1, 2))) == 1
    assert len(s.read("X", end=date(2024, 1, 1))) == 1


def test_absent_symbol_is_empty(tmp_path):
    s = Store(tmp_path)
    assert s.read("NSE:NIFTYBEES").empty and s.last_date("NSE:NIFTYBEES") is None


def test_write_leaves_no_temp_file_and_sets_last_date(tmp_path):
    s = Store(tmp_path)
    s.write("X", DF)
    assert [p.name for p in tmp_path.iterdir()] == ["x.parquet"]
    assert s.last_date("X") == date(2024, 1, 2)
