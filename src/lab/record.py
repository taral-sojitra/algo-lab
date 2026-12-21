"""The recorded way to run a backtest: every run lands in the trial register with its report.

Use this (not run_backtest directly) whenever results will inform a decision, so every try is counted.
"""
from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from lab.checks.run_checks import CheckReport, run_checks
from lab.config import LabConfig
from lab.data.store import Store
from lab.errors import LabError
from lab.paths import ProjectPaths
from lab.results.artifacts import load_run, save_run, trial_record_from
from lab.results.report import build_report
from lab.results.trials import TrialRegister, code_version, new_run_id
from lab.run import RunOutcome, RunSpec, run_backtest


@dataclass(frozen=True)
class RecordedRun:
    outcome: RunOutcome
    run_id: str
    run_dir: Path
    report_path: Path
    variants: int
    runs: int
    unlocks: int
    variants_total: int = 0      # distinct variants of every strategy on this data source


def run_and_record(spec: RunSpec, cfg: LabConfig, paths: ProjectPaths, now: datetime) -> RecordedRun:
    register = TrialRegister(paths.trials_db)
    pinned = register.pin_holdout(cfg.run.holdout_start)
    holdout_start = min(pinned, cfg.run.holdout_start)      # config can make the hold-out longer, never shorter
    outcome = run_backtest(spec, cfg, Store(paths.candles_dir(spec.data_source)), holdout_start=holdout_start)

    run_id = new_run_id(now, outcome.strategy_name, outcome.strategy_params, paths.runs_dir)
    report_path = paths.runs_dir / run_id / "report.html"
    version = code_version(paths.root)
    register.record(trial_record_from(outcome, run_id, now, version, cfg.sha256, str(report_path)))
    variants = register.count_variants(outcome.strategy_name, spec.data_source)
    runs = register.count_runs(outcome.strategy_name, spec.data_source)
    unlocks = register.count_unlocks(spec.data_source)
    variants_total = register.count_all_variants(spec.data_source)
    run_dir = save_run(outcome, run_id, paths.runs_dir, variants_tried=variants, runs_total=runs,
                       unlocks=unlocks, code_version=version, cfg=cfg)
    report_path.write_text(build_report(load_run(run_dir)), encoding="utf-8")
    return RecordedRun(outcome, run_id, run_dir, report_path, variants, runs, unlocks, variants_total)


def refuse_holdout_dates(spec: RunSpec, cfg: LabConfig, paths: ProjectPaths, command: str) -> None:
    """lab check and lab screen never open the hold-out: refuse hold-out dates before anything is recorded."""
    pinned = TrialRegister(paths.trials_db).pin_holdout(cfg.run.holdout_start)
    holdout = min(pinned, cfg.run.holdout_start)
    for label, value in (("start", spec.start), ("end", spec.end)):
        if value is not None and value >= holdout:
            raise LabError(f"{command} never opens the hold-out, which starts {holdout}. "
                           f"Pick a {label} date before it.")


@dataclass(frozen=True)
class RecordedCheck:
    recorded: RecordedRun
    checks: CheckReport


def check_and_record(spec: RunSpec, cfg: LabConfig, paths: ProjectPaths, now: datetime,
                     progress: Callable[[str], None] = lambda _: None) -> RecordedCheck:
    """`lab check`: the run is recorded as one try, then the robustness checks run on it. Never opens the hold-out."""
    if spec.unlock_holdout:
        raise LabError("lab check never opens the hold-out. Use `lab backtest --unlock-holdout` for that, once.")
    refuse_holdout_dates(spec, cfg, paths, "lab check")
    rec = run_and_record(spec, cfg, paths, now)
    checks = run_checks(rec.outcome, cfg, Store(paths.candles_dir(spec.data_source)), rec.outcome.holdout_start,
                        rec.variants_total, progress)
    (rec.run_dir / "checks.json").write_text(json.dumps(checks.to_dict(), indent=2))
    rec.report_path.write_text(build_report(load_run(rec.run_dir)), encoding="utf-8")
    return RecordedCheck(rec, checks)
