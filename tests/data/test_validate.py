from datetime import date
import pandas as pd
from lab.data.validate import validate, validate_store
from lab.data.store import Store
from lab.data.synthetic import write_synthetic_store
from lab.config import load_config
from tests.helpers import candles, CONFIG


def kinds(issues):
    return [(i.kind, i.date) for i in issues]


ARGS = dict(has_volume=False, jump_threshold=0.08, reference=None, max_gap_weekdays=4)


def test_bad_ohlc_and_nonpositive_prices():
    df = candles([("2024-01-01", 100, 101, 99, 100), ("2024-01-02", 100, 106, 105, 100),
                  ("2024-01-03", 0.0, 101, 0.0, 100)])
    assert kinds(validate(df, **ARGS)) == [("bad_ohlc", date(2024, 1, 2)), ("bad_ohlc", date(2024, 1, 3)),
                                          ("jump", date(2024, 1, 3))]


def test_overnight_jump_threshold():
    df = candles([("2024-01-01", 100, 101, 99, 100), ("2024-01-02", 109, 110, 108, 109),
                  ("2024-01-03", 116, 117, 115, 116)])
    assert kinds(validate(df, **ARGS)) == [("jump", date(2024, 1, 2))]   # +9% flagged, +6.4% not


def test_zero_volume_only_when_series_has_volume():
    df = candles([("2024-01-01", 100, 101, 99, 100)], volume=0)
    assert validate(df, **ARGS) == []
    assert kinds(validate(df, **{**ARGS, "has_volume": True})) == [("zero_volume", date(2024, 1, 1))]


def test_missing_day_against_reference_within_series_range():
    ref = candles([(d, 1, 1, 1, 1) for d in ["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04"]])
    df = candles([(d, 1, 1, 1, 1) for d in ["2024-01-02", "2024-01-04"]])
    assert kinds(validate(df, **{**ARGS, "reference": ref})) == [("missing_day", date(2024, 1, 3))]


def test_long_gap_without_reference():
    df = candles([("2024-01-01", 1, 1, 1, 1), ("2024-01-15", 1, 1, 1, 1),   # 9 weekdays missing
                  ("2024-01-19", 1, 1, 1, 1), ("2024-01-22", 1, 1, 1, 1)])  # Fri -> Mon is fine
    assert kinds(validate(df, **ARGS)) == [("long_gap", date(2024, 1, 15))]


def test_validate_store_covers_every_stored_symbol(tmp_path):
    cfg = load_config(CONFIG)
    s = Store(tmp_path)
    write_synthetic_store(cfg, s, end=date(2001, 12, 31))
    out = validate_store(cfg, s)
    assert set(out) == {i.symbol for i in cfg.instruments}
    assert not [i for i in out["NSE:NIFTYBEES"] if i.kind in ("zero_volume", "missing_day")]


def test_accepted_dates_are_not_reported():
    df = candles([("2024-01-01", 100, 101, 99, 100), ("2024-01-02", 109, 110, 108, 109)])
    assert validate(df, **ARGS, accepted_dates={date(2024, 1, 2)}) == []
    gap = candles([("2024-01-01", 1, 1, 1, 1), ("2024-01-15", 1, 1, 1, 1)])      # a checked market closure
    assert validate(gap, **ARGS, accepted_dates={date(2024, 1, 15)}) == []


def test_stale_opens_and_flat_bars_are_flagged_once_per_series():
    rows = [("2024-01-01", 100, 101, 99, 100)] + [(d, 100, 100, 100, 100) for d in
                                                  ["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]]
    issues = validate(candles(rows), **ARGS, stale_open_share=0.10)
    assert kinds(issues) == [("stale_opens", date(2024, 1, 2)), ("flat_bars", date(2024, 1, 2))]
    assert "4 of 4" in issues[0].detail


def test_an_occasional_open_at_the_previous_close_is_fine():
    days = pd.bdate_range("2024-01-01", periods=21)
    rows = [(str(d.date()), 100 + i + 0.5, 101 + i + 0.5, 99 + i, 100 + i) for i, d in enumerate(days)]
    rows[10] = (str(days[10].date()), 109, 111, 108, 110)          # opens exactly at the previous close once
    assert validate(candles(rows), **ARGS, stale_open_share=0.10) == []


def test_flat_years_are_flagged_even_when_the_whole_series_looks_fine():
    flat = [(str(d.date()), 100 + i, 100 + i, 100 + i, 100 + i)                # 2010: one price a day
            for i, d in enumerate(pd.bdate_range("2010-11-01", "2010-12-31"))]
    good = [(str(d.date()), 145 + i + 0.5, 146.5 + i, 144 + i, 145 + i)        # 2011-2012: real candles
            for i, d in enumerate(pd.bdate_range("2011-01-03", periods=480))]
    issues = validate(candles(flat + good), **ARGS, stale_open_share=0.10)    # 44 of 524 bars: 8% overall
    assert kinds(issues) == [("flat_bars", date(2010, 11, 1))] and "in 2010" in issues[0].detail
