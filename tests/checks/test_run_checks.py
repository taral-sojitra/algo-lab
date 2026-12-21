import dataclasses
import json
from datetime import date, timedelta
import numpy as np
import pytest
from lab.checks.run_checks import (CheckReport, CheckResult, check_both_halves, check_other_indexes,
                                   check_random_timing, doubled_costs, other_indexes, run_checks, split_halves)
from lab.config import ChecksConfig, load_config
from lab.data.store import Store
from lab.data.synthetic import write_synthetic_store
from lab.run import RunSpec, run_backtest
from tests.helpers import CONFIG, etf_costs

TEST_FROM = {"NSE:NIFTY BANK": date(2017, 1, 2), "NSE:NIFTY NEXT 50": date(2017, 1, 2)}


@pytest.fixture(scope="module")
def cfg():
    base = load_config(CONFIG)
    insts = tuple(dataclasses.replace(i, test_from=TEST_FROM.get(i.symbol)) for i in base.instruments)
    return dataclasses.replace(base, instruments=insts,
                               checks=ChecksConfig(random_runs=40, reshuffles=200, base_share=0.5))


@pytest.fixture(scope="module")
def store(cfg, tmp_path_factory):
    s = Store(tmp_path_factory.mktemp("synthetic"))
    write_synthetic_store(cfg, s, date(2024, 12, 31))
    return s


@pytest.fixture(scope="module")
def main(cfg, store):
    return run_backtest(RunSpec("trend_filter", {}, "NSE:NIFTY 50", "synthetic", start=date(2017, 1, 2)), cfg, store)


def test_run_checks_returns_six_numbered_checks_and_is_repeatable(cfg, store, main):
    r1 = run_checks(main, cfg, store, date(2023, 1, 1), variants=1)
    assert [c.number for c in r1.results] == [1, 2, 3, 4, 5, 6] and all(c.detail for c in r1.results)
    assert r1.verdict == ("PASS" if all(c.passed for c in r1.results) else "FAIL")
    assert r1 == run_checks(main, cfg, store, date(2023, 1, 1), variants=1)
    assert json.loads(json.dumps(r1.to_dict()))["results"][0]["name"] == "Beats buy-and-hold"


def test_verdict_needs_all_six():
    ok = tuple(CheckResult(i, "x", True, "d") for i in range(1, 7))
    assert CheckReport(ok, None, None, 0).verdict == "PASS"
    assert CheckReport(ok[:5], None, None, 0).verdict == "FAIL"
    assert CheckReport(ok[:5] + (CheckResult(6, "x", False, "d"),), None, None, 0).failed == 1


def test_doubled_costs_and_halves_and_other_indexes(cfg):
    d = doubled_costs(etf_costs())
    assert d.stamp_duty_buy_rate == 0.0003 and d.dp_charge_per_sell_inr == 30.68 and d.slippage_bps == 10 and d.verified is False
    days = [date(2020, 1, 1) + timedelta(days=i) for i in range(5)]
    assert split_halves(days) == ((days[0], days[1]), (days[2], days[4]))
    assert [i.symbol for i in other_indexes(cfg, "NSE:NIFTY 50")] == ["NSE:NIFTY BANK", "NSE:NIFTY NEXT 50"]


def test_random_timing_needs_variants_aware_share(cfg, store, main):
    c = check_random_timing(main, cfg, store, variants=5, rng=np.random.default_rng(7), progress=lambda _: None)
    assert "needs 90%" in c.detail and "200 random runs" in c.detail     # base 0.5, 5 variants -> 0.9 -> 200 runs


def test_no_trades_fails_random_timing(cfg, main):
    empty = dataclasses.replace(main, strategy=dataclasses.replace(main.strategy, trades=[]))
    c = check_random_timing(empty, cfg, None, 1, np.random.default_rng(7), lambda _: None)
    assert not c.passed and "no trades" in c.detail


def test_dense_trades_fail_random_timing_with_message(cfg, store, main, monkeypatch):
    monkeypatch.setattr("lab.checks.run_checks.holding_periods", lambda trades, dates: [len(dates)] * 2)
    c = check_random_timing(main, cfg, store, 1, np.random.default_rng(7), lambda _: None)
    assert not c.passed and "too dense" in c.detail


def test_missing_other_index_data_counts_as_no_edge(cfg, store, main, tmp_path):
    empty_store = Store(tmp_path / "empty")
    empty_store.write("NSE:NIFTY 50", store.read("NSE:NIFTY 50"))
    c = check_other_indexes(main, cfg, empty_store, date(2023, 1, 1))
    assert not c.passed and c.detail.count("no data") == 2


def test_short_window_halves_fail_without_crashing(cfg, store):
    short = run_backtest(RunSpec("trend_filter", {}, "NSE:NIFTY 50", "synthetic",
                                 start=date(2022, 12, 28), end=date(2022, 12, 30)), cfg, store)   # 3 bars: halves of 1 and 2
    c = check_both_halves(short, cfg, store, date(2023, 1, 1))
    assert not c.passed and "could not run" in c.detail


def test_progress_reports_the_variant_aware_count_and_moves(cfg, store, main):
    seen = []
    check_random_timing(main, cfg, store, 5, np.random.default_rng(7), seen.append)
    assert "200 backtests" in seen[0] and "90%" in seen[0] and len(seen) >= 10


def test_too_little_room_fails_random_timing(cfg, store, main, monkeypatch):
    monkeypatch.setattr("lab.checks.run_checks.holding_periods", lambda trades, dates: [len(dates) - 2])
    c = check_random_timing(main, cfg, store, 1, np.random.default_rng(7), lambda _: None)
    assert not c.passed and "too little room" in c.detail


def test_range_strategies_skip_indexes_with_one_price_a_day(cfg, store, tmp_path):
    from lab.checks.run_checks import flat_share
    flat = store.read("NSE:NIFTY BANK").copy()
    flat[["open", "high", "low"]] = flat[["close"]].to_numpy().repeat(3, axis=1)
    s2 = Store(tmp_path / "flat")
    s2.write("NSE:NIFTY 50", store.read("NSE:NIFTY 50"))
    s2.write("NSE:NIFTY BANK", flat)
    s2.write("NSE:NIFTY NEXT 50", flat)
    assert flat_share(flat, date(2017, 1, 2), date(2022, 12, 30)) == 1.0
    assert flat_share(store.read("NSE:NIFTY BANK"), date(2017, 1, 2), date(2022, 12, 30)) < 0.1
    spec = RunSpec("ibs", {}, "NSE:NIFTY 50", "synthetic", start=date(2017, 1, 2))
    c = check_other_indexes(run_backtest(spec, cfg, s2), cfg, s2, date(2023, 1, 1))
    assert not c.passed and "no other index has real daily highs and lows" in c.detail and "one price a day" in c.detail
    trend = run_backtest(RunSpec("trend_filter", {}, "NSE:NIFTY 50", "synthetic", start=date(2017, 1, 2)), cfg, s2)
    assert "one price a day" not in check_other_indexes(trend, cfg, s2, date(2023, 1, 1)).detail


def test_share_display_never_rounds_up():
    from lab.checks.run_checks import _share
    assert _share(0.95) == "95%" and _share(0.554) == "55.4%" and _share(0.9975) == "99.75%" and _share(0.9995) == "99.95%"


def test_run_checks_refuses_an_opened_holdout(cfg, store, main):
    from lab.errors import LabError
    opened = dataclasses.replace(main, spec=dataclasses.replace(main.spec, unlock_holdout=True, unlock_reason="x" * 12))
    with pytest.raises(LabError, match="hold-out"):
        run_checks(opened, cfg, store, date(2023, 1, 1), variants=1)


def test_report_records_the_settings_used(cfg, store, main):
    r = run_checks(main, cfg, store, date(2023, 1, 1), variants=3)
    s = r.to_dict()["settings"]
    assert s["seed"] == 7 and s["base_share"] == 0.5 and s["variants_total"] == 3
    assert s["random_runs_used"] == 120 and abs(s["required_share"] - (1 - 0.5 / 3)) < 1e-12


def test_majority_rule():
    from lab.checks.run_checks import majority
    assert majority(2, 3) and majority(1, 1) and not majority(1, 2) and not majority(0, 0)


def test_other_index_with_shorter_data_says_so(cfg, store, main, tmp_path):
    s2 = Store(tmp_path / "short")
    for sym in ("NSE:NIFTY 50", "NSE:NIFTY NEXT 50"):
        s2.write(sym, store.read(sym))
    bank = store.read("NSE:NIFTY BANK")
    s2.write("NSE:NIFTY BANK", bank[bank["date"] <= "2021-12-31"])
    c = check_other_indexes(main, cfg, s2, date(2023, 1, 1))
    assert "NSE:NIFTY BANK" in c.detail and "to 2021-12-31" in c.detail


def test_random_timing_replays_the_strategys_own_trades(cfg, store, main):
    from lab.checks.random_timing import holding_periods, schedule_strategy
    from lab.engine.backtest import run_engine
    from lab.run import engine_settings
    dates = [d.date() for d in main.strategy.equity["date"]]
    index = {d: i for i, d in enumerate(dates)}
    own = [(index[t.entry_date], index[t.exit_date]) for t in main.strategy.trades if t.exit_reason != "end"]
    data = store.read("NSE:NIFTY 50")
    data = data[data["date"] <= str(main.end)].reset_index(drop=True)
    first_row = int(np.searchsorted(data["date"].to_numpy(), np.datetime64(main.start)))
    replay = run_engine(data, schedule_strategy(own, dates, first_row), main.start,
                        engine_settings(cfg, cfg.instrument("NSE:NIFTY 50")))
    assert [(t.entry_date, t.exit_date) for t in replay.trades] == [
        (t.entry_date, t.exit_date) for t in main.strategy.trades if t.exit_reason != "end"]


def test_nearby_settings_that_need_more_history_start_later(cfg, store):
    data = store.read("NSE:NIFTY 50")
    earliest = run_backtest(RunSpec("trend_filter", {}, "NSE:NIFTY 50", "synthetic", end=date(2001, 12, 31)), cfg, store)
    from lab.checks.run_checks import check_nearby_settings
    c = check_nearby_settings(earliest, cfg, store, date(2023, 1, 1))
    assert "starts later: sma_days 240 from" in c.detail and data["date"].iloc[239].date().isoformat() in c.detail


def test_checks_never_read_a_candle_after_the_window(cfg, store, main, monkeypatch):
    import lab.checks.run_checks as rc
    import lab.run as run_module
    latest = []
    for module in (rc, run_module):
        real = module.run_engine
        def spy(candles, *a, _real=real, **k):
            latest.append(candles["date"].max())
            return _real(candles, *a, **k)
        monkeypatch.setattr(module, "run_engine", spy)
    run_checks(main, cfg, store, date(2023, 1, 1), variants=1)
    assert latest and max(latest) <= np.datetime64(main.end)
