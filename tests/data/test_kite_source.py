from datetime import date, datetime
import pandas as pd
import pytest
from kiteconnect import exceptions as kx
from lab.data.kite_source import KiteSource, make_kite_client
from lab.data.kite_session import IST
from lab.errors import LabError, SessionExpiredError, TransientSourceError


class FakeClient:
    def __init__(self, rows=(), exc=None):
        self.rows, self.exc, self.calls = list(rows), exc, []

    def instruments(self, exchange):
        return [{"instrument_token": 256265, "tradingsymbol": "NIFTY 50", "exchange": "NSE"},
                {"instrument_token": 2707457, "tradingsymbol": "NIFTYBEES", "exchange": "NSE"}]

    def historical_data(self, token, from_date, to_date, interval, **kw):
        self.calls.append((token, from_date, to_date, interval))
        if self.exc:
            raise self.exc
        return self.rows


ROW = {"date": datetime(2024, 1, 2, 0, 0, tzinfo=IST), "open": 1.0, "high": 2.0, "low": 0.5, "close": 1.5, "volume": 0}


def test_ist_midnight_becomes_same_calendar_date():
    c = FakeClient([ROW])
    df = KiteSource(c).fetch("NSE:NIFTY 50", date(2024, 1, 1), date(2024, 1, 5))
    assert df["date"].iloc[0] == pd.Timestamp("2024-01-02")
    # the documented format is "yyyy-mm-dd hh:mm:ss": pass full datetimes so the client formats them
    assert c.calls == [(256265, datetime(2024, 1, 1, 0, 0, 0), datetime(2024, 1, 5, 23, 59, 59), "day")]


def test_empty_response_and_unknown_symbol():
    assert KiteSource(FakeClient()).fetch("NSE:NIFTYBEES", date(2024, 1, 1), date(2024, 1, 5)).empty
    with pytest.raises(LabError, match="NSE:RELIANCE"):
        KiteSource(FakeClient()).fetch("NSE:RELIANCE", date(2024, 1, 1), date(2024, 1, 5))


@pytest.mark.parametrize("exc,expected", [(kx.TokenException("x"), SessionExpiredError),
                                          (kx.NetworkException("x"), TransientSourceError)])
def test_kite_errors_are_translated(exc, expected):
    with pytest.raises(expected):
        KiteSource(FakeClient(exc=exc)).fetch("NSE:NIFTY 50", date(2024, 1, 1), date(2024, 1, 5))


def test_make_client_needs_key_and_session(tmp_path):
    now = datetime(2024, 1, 2, 9, tzinfo=IST)
    with pytest.raises(LabError, match="KITE_API_KEY"):
        make_kite_client({}, tmp_path / "s.json", now)
    with pytest.raises(LabError, match="lab login"):
        make_kite_client({"KITE_API_KEY": "k"}, tmp_path / "s.json", now)


def test_other_kite_refusals_become_plain_errors():
    exc = kx.PermissionException("Insufficient permission for that call.")
    with pytest.raises(LabError, match="PermissionException") as info:
        KiteSource(FakeClient(exc=exc)).fetch("NSE:NIFTY 50", date(2024, 1, 1), date(2024, 1, 5))
    assert not isinstance(info.value, (SessionExpiredError, TransientSourceError))


@pytest.mark.parametrize("exc", [kx.GeneralException("Too many requests", code=429),
                                 kx.GeneralException("Bad gateway", code=502),
                                 kx.InputException("Service unavailable", code=503)])
def test_rate_limit_and_server_errors_are_retried(exc):
    with pytest.raises(TransientSourceError):
        KiteSource(FakeClient(exc=exc)).fetch("NSE:NIFTY 50", date(2024, 1, 1), date(2024, 1, 5))
