from datetime import date, datetime
from lab.results.trials import TrialRecord, TrialRegister, code_version, new_run_id, variant_key


def rec(run_id, params, unlocked=False, created=datetime(2026, 12, 19, 10, 15), strategy="trend_filter",
        source="synthetic"):
    return TrialRecord(run_id, created, strategy, params, "NSE:NIFTY 50", source, date(2015, 1, 1),
                       date(2022, 12, 30), "abc1234", unlocked, "final hold-out check" if unlocked else None,
                       "f" * 64, {"cagr_after_tax": 0.08}, f"runs/{run_id}/report.html")


def test_variant_key_ignores_key_order():
    assert variant_key("t", {"a": 1, "b": 2}) == variant_key("t", {"b": 2, "a": 1}) != variant_key("t", {"a": 2, "b": 2})


def test_counts_variants_runs_and_unlocks(tmp_path):
    reg = TrialRegister(tmp_path / "trials.sqlite")
    reg.record(rec("r1", {"sma_days": 200}))
    reg.record(rec("r2", {"sma_days": 200}))
    assert (reg.count_variants("trend_filter", "synthetic"), reg.count_runs("trend_filter", "synthetic")) == (1, 2)
    reg.record(rec("r3", {"sma_days": 150}, unlocked=True, created=datetime(2026, 12, 19, 11)))
    assert reg.count_variants("trend_filter", "synthetic") == 2 and reg.count_unlocks("synthetic") == 1
    rows = reg.list_runs()
    assert rows[0].run_id == "r3" and rows[0].unlock_reason == "final hold-out check"


def test_counts_are_kept_per_data_source_and_unlocks_cover_all_strategies(tmp_path):
    reg = TrialRegister(tmp_path / "trials.sqlite")
    for i in range(3):
        reg.record(rec(f"s{i}", {"sma_days": 100 + i}))                      # practice runs on synthetic data
    reg.record(rec("k1", {"sma_days": 200}, source="kite"))
    reg.record(rec("k2", {"entry_days": 55}, unlocked=True, strategy="breakout", source="kite"))
    assert reg.count_variants("trend_filter", "kite") == 1 and reg.count_runs("trend_filter", "kite") == 1
    assert reg.count_unlocks("kite") == 1 and reg.count_unlocks("synthetic") == 0


def test_holdout_start_is_pinned_on_first_use(tmp_path):
    reg = TrialRegister(tmp_path / "trials.sqlite")
    assert reg.pin_holdout(date(2023, 1, 1)) == date(2023, 1, 1)
    assert TrialRegister(tmp_path / "trials.sqlite").pin_holdout(date(2030, 1, 1)) == date(2023, 1, 1)


def test_run_id_format_and_collision(tmp_path):
    rid = new_run_id(datetime(2026, 12, 19, 10, 15), "trend_filter", {"sma_days": 200}, tmp_path)
    assert rid.startswith("20261219-101500-trend_filter-") and len(rid.rsplit("-", 1)[1]) == 6
    (tmp_path / rid).mkdir()
    assert new_run_id(datetime(2026, 12, 19, 10, 15), "trend_filter", {"sma_days": 200}, tmp_path) == rid + "-2"


def test_code_version_outside_git(tmp_path):
    assert code_version(tmp_path) == "unknown"


def test_count_all_variants_spans_strategies(tmp_path):
    reg = TrialRegister(tmp_path / "t.sqlite")
    reg.record(rec("r1", {"sma_days": 200}))
    reg.record(rec("r2", {"sma_days": 150}))
    reg.record(rec("r3", {}, strategy="breakout"))
    reg.record(rec("r4", {"sma_days": 200}))
    assert reg.count_all_variants("synthetic") == 3 and reg.count_variants("trend_filter", "synthetic") == 2
    assert reg.count_all_variants("kite") == 0
