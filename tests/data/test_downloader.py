from datetime import date
import pytest
from lab.config import load_config
from lab.data.downloader import RateLimiter, chunk_ranges, update_symbol
from lab.data.store import Store
from lab.data.synthetic import make_synthetic
from lab.errors import SessionExpiredError, TransientSourceError
from tests.helpers import CONFIG, FakeSource

CFG = load_config(CONFIG).data
SERIES = make_synthetic(date(2000, 1, 1), date(2010, 12, 31), seed=1)
NOOP = RateLimiter(1e9, sleep=lambda s: None)


def run(src, store, today=date(2010, 12, 31), sleeps=None):
    return update_symbol(src, store, "X", history_start=date(2000, 1, 1), today=today, data_cfg=CFG,
                         limiter=NOOP, sleep=(sleeps.append if sleeps is not None else lambda s: None))


def test_chunk_ranges():
    assert chunk_ranges(date(2000, 1, 1), date(2010, 12, 31), 2000) == [
        (date(2000, 1, 1), date(2005, 6, 22)), (date(2005, 6, 23), date(2010, 12, 13)),
        (date(2010, 12, 14), date(2010, 12, 31))]


def test_fresh_download_stores_full_series_in_chunks(tmp_path):
    src, s = FakeSource(SERIES), Store(tmp_path)
    r = run(src, s)
    assert len(src.calls) == 3 and r.rows_added == len(SERIES) and not r.readjusted
    assert s.read("X").equals(SERIES)


def test_incremental_update_overlaps_and_adds_new_rows(tmp_path):
    s = Store(tmp_path)
    s.write("X", SERIES[SERIES["date"] <= "2010-06-30"])
    src = FakeSource(SERIES)
    r = run(src, s)
    assert src.calls[0][0] == date(2010, 5, 31)            # 2010-06-30 minus 30 days
    assert s.read("X").equals(SERIES) and r.rows_added == (SERIES["date"] > "2010-06-30").sum()


def test_readjusted_history_triggers_full_redownload(tmp_path):
    s = Store(tmp_path)
    old = SERIES[SERIES["date"] <= "2010-06-30"].copy()
    old[["open", "high", "low", "close"]] *= 1.1               # as stored before a split adjustment
    s.write("X", old)
    src = FakeSource(SERIES)
    r = run(src, s)
    assert r.readjusted and src.calls[1][0] == date(2000, 1, 1)
    assert s.read("X").equals(SERIES)


def test_session_expiry_keeps_saved_chunks_and_resume_continues(tmp_path):
    s = Store(tmp_path)
    with pytest.raises(SessionExpiredError):
        run(FakeSource(SERIES, fail_on_call={2: SessionExpiredError("run `lab login`")}), s)
    assert s.last_date("X") <= date(2005, 6, 22)
    run(FakeSource(SERIES), s)
    assert s.read("X").equals(SERIES)


def test_transient_errors_retry_with_backoff_then_give_up(tmp_path):
    sleeps = []
    run(FakeSource(SERIES, fail_on_call={1: TransientSourceError("net")}), Store(tmp_path / "a"), sleeps=sleeps)
    assert sleeps == [1.0] and Store(tmp_path / "a").read("X").equals(SERIES)
    boom = {1: TransientSourceError("net"), 2: TransientSourceError("net"), 3: TransientSourceError("net")}
    with pytest.raises(TransientSourceError):
        run(FakeSource(SERIES, fail_on_call=boom), Store(tmp_path / "b"))


def test_rate_limiter_spaces_calls():
    t, slept = [0.0], []

    def sleep(x):
        slept.append(x)
        t[0] += x
    lim = RateLimiter(3, clock=lambda: t[0], sleep=sleep)
    lim.wait(); lim.wait(); lim.wait()
    assert slept == pytest.approx([1 / 3, 1 / 3])


def test_readjustment_older_than_the_overlap_is_caught(tmp_path):
    s = Store(tmp_path)
    old = SERIES[SERIES["date"] <= "2010-06-30"].copy()
    early = old["date"] < "2008-01-01"
    old.loc[early, ["open", "high", "low", "close"]] *= 2     # Kite later halved these old prices (a split)
    s.write("X", old)
    r = run(FakeSource(SERIES), s)
    assert r.readjusted and s.read("X").equals(SERIES)


def test_today_is_only_fetched_once_the_day_is_final():
    from datetime import datetime
    from lab.data.downloader import last_complete_day
    from lab.data.kite_session import IST
    assert last_complete_day(datetime(2024, 1, 2, 15, 59, tzinfo=IST)) == date(2024, 1, 1)
    assert last_complete_day(datetime(2024, 1, 2, 16, 0, tzinfo=IST)) == date(2024, 1, 2)
