import pytest
from lab.data.candles import check_candles, CANDLE_COLUMNS
from lab.errors import LabError
from tests.helpers import candles


def test_check_orders_columns_and_sorts():
    df = candles([("2024-01-02", 1, 2, 0.5, 1.5), ("2024-01-01", 1, 2, 0.5, 1.2)])[::-1].iloc[:, ::-1]
    out = check_candles(df)
    assert list(out.columns) == CANDLE_COLUMNS
    assert out["date"].is_monotonic_increasing and out["volume"].dtype == "int64"


def test_duplicate_dates_rejected():
    with pytest.raises(LabError, match="duplicate date"):
        check_candles(candles([("2024-01-01", 1, 2, 0.5, 1), ("2024-01-01", 1, 2, 0.5, 1)]))


def test_nan_price_rejected():
    df = candles([("2024-01-01", 1, 2, 0.5, 1)])
    df.loc[0, "close"] = float("nan")
    with pytest.raises(LabError, match="missing values"):
        check_candles(df)
