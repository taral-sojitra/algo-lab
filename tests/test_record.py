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
