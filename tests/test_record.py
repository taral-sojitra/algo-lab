import dataclasses
from datetime import date, datetime
from lab.config import load_config
from lab.data.store import Store
from lab.data.synthetic import write_synthetic_store
from lab.paths import ProjectPaths
from lab.record import run_and_record
from lab.results.trials import TrialRegister
from lab.run import RunSpec
from tests.helpers import CONFIG

SPEC = RunSpec("trend_filter", {}, "NSE:NIFTY 50", "synthetic")


def project(tmp_path):
    paths, cfg = ProjectPaths(tmp_path), load_config(CONFIG)
    write_synthetic_store(cfg, Store(paths.candles_dir("synthetic")), date(2024, 12, 31))
    return paths, cfg


def test_run_and_record_saves_registers_and_reports(tmp_path):
    paths, cfg = project(tmp_path)
    r = run_and_record(SPEC, cfg, paths, datetime(2026, 12, 19, 10))
    assert r.report_path.exists() and (r.variants, r.runs, r.unlocks) == (1, 1, 0)
    assert TrialRegister(paths.trials_db).list_runs()[0].run_id == r.run_id


def test_moving_the_holdout_later_in_config_does_not_open_it(tmp_path):
    paths, cfg = project(tmp_path)
    run_and_record(SPEC, cfg, paths, datetime(2026, 12, 19, 10))                  # pins 2023-01-01
    later = dataclasses.replace(cfg, run=dataclasses.replace(cfg.run, holdout_start=date(2030, 1, 1)))
    r = run_and_record(SPEC, later, paths, datetime(2026, 12, 19, 11))
    assert r.outcome.end == date(2022, 12, 30) and r.unlocks == 0
    earlier = dataclasses.replace(cfg, run=dataclasses.replace(cfg.run, holdout_start=date(2020, 1, 1)))
    assert run_and_record(SPEC, earlier, paths, datetime(2026, 12, 19, 12)).outcome.end < date(2020, 1, 1)


def small_project(tmp_path):
    import dataclasses as dc
    from lab.config import ChecksConfig
    paths, cfg = project(tmp_path)
    keep = {"NSE:NIFTY BANK", "NSE:NIFTY NEXT 50"}
    insts = tuple(dc.replace(i, test_from=date(2017, 1, 2) if i.symbol in keep else None) for i in cfg.instruments)
    return paths, dc.replace(cfg, instruments=insts, checks=ChecksConfig(random_runs=40, reshuffles=200, base_share=0.5))


def test_check_and_record_counts_one_try_and_saves_checks(tmp_path):
    import json
    from lab.record import check_and_record
    paths, cfg = small_project(tmp_path)
    r = check_and_record(RunSpec("trend_filter", {}, "NSE:NIFTY 50", "synthetic", start=date(2017, 1, 2)),
                         cfg, paths, datetime(2026, 12, 21, 10))
    assert len(TrialRegister(paths.trials_db).list_runs()) == 1
    saved = json.loads((r.recorded.run_dir / "checks.json").read_text())
    assert saved["verdict"] == r.checks.verdict and len(saved["results"]) == 6
    assert "Robustness checks" in r.recorded.report_path.read_text()


def test_check_refuses_to_open_the_holdout(tmp_path):
    import pytest
    from lab.errors import LabError
    from lab.record import check_and_record
    paths, cfg = small_project(tmp_path)
    with pytest.raises(LabError, match="hold-out"):
        check_and_record(RunSpec("trend_filter", {}, "NSE:NIFTY 50", "synthetic", unlock_holdout=True,
                                 unlock_reason="checking everything"), cfg, paths, datetime(2026, 12, 21, 10))
    assert TrialRegister(paths.trials_db).list_runs() == []


def test_check_bar_counts_all_strategies(tmp_path):
    from lab.record import check_and_record
    paths, cfg = small_project(tmp_path)
    run_and_record(RunSpec("breakout", {}, "NSE:NIFTY 50", "synthetic", start=date(2017, 1, 2)), cfg, paths,
                   datetime(2026, 12, 21, 9))
    r = check_and_record(RunSpec("trend_filter", {}, "NSE:NIFTY 50", "synthetic", start=date(2017, 1, 2)),
                         cfg, paths, datetime(2026, 12, 21, 10))
    assert r.recorded.variants == 1 and r.recorded.variants_total == 2
    assert "needs 75%" in r.checks.results[1].detail and r.checks.variants_total == 2    # base 0.5, 2 variants


def test_check_with_dates_in_the_holdout_does_not_suggest_unlocking(tmp_path):
    import pytest
    from lab.errors import LabError
    from lab.record import check_and_record
    paths, cfg = small_project(tmp_path)
    with pytest.raises(LabError) as err:
        check_and_record(RunSpec("trend_filter", {}, "NSE:NIFTY 50", "synthetic", end=date(2023, 6, 30)),
                         cfg, paths, datetime(2026, 12, 21, 10))
    assert "never opens the hold-out" in str(err.value) and "--unlock-holdout" not in str(err.value)
    assert TrialRegister(paths.trials_db).list_runs() == []
