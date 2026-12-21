"""`lab screen`: run a batch of strategies at their registered settings through the cheap checks
(1, 3, 4, 5, 6: everything but random timing). Each strategy is recorded as one try."""
from __future__ import annotations

import dataclasses
import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime

from lab.checks.run_checks import (CheckResult, check_beats_buy_and_hold, check_both_halves, check_costs_doubled,
                                   check_nearby_settings, check_other_indexes)
from lab.config import LabConfig
from lab.data.store import Store
from lab.errors import LabError
from lab.paths import ProjectPaths
from lab.record import refuse_holdout_dates, run_and_record
from lab.run import RunSpec


@dataclass(frozen=True)
class ScreenRow:
    strategy: str
    run_id: str | None
    results: tuple[CheckResult, ...]
    error: str | None
    start: date | None = None          # the window the strategy was screened on
    end: date | None = None

    @property
    def survived(self) -> bool:
        return self.error is None and len(self.results) == 5 and all(c.passed for c in self.results)


def screen(names: tuple[str, ...], symbol: str, data_source: str, start: date | None, end: date | None,
           cfg: LabConfig, paths: ProjectPaths, now: datetime,
           progress: Callable[[str], None] = lambda _: None) -> list[ScreenRow]:
    store = Store(paths.candles_dir(data_source))
    rows: list[ScreenRow] = []
    for i, name in enumerate(names, 1):
        progress(f"{name} ({i} of {len(names)}) ...")
        run_id = None
        try:
            spec = RunSpec(name, {}, symbol, data_source, start, end)
            refuse_holdout_dates(spec, cfg, paths, "lab screen")
            rec = run_and_record(spec, cfg, paths, now)
            run_id = rec.run_id
            main, holdout = rec.outcome, rec.outcome.holdout_start
            results = (check_beats_buy_and_hold(main),
                       check_costs_doubled(main, cfg, store, holdout),
                       check_nearby_settings(main, cfg, store, holdout),
                       check_both_halves(main, cfg, store, holdout),
                       check_other_indexes(main, cfg, store, holdout))
            row = ScreenRow(name, rec.run_id, results, None, main.start, main.end)
            (rec.run_dir / "screen.json").write_text(json.dumps(
                {"survived": row.survived, "results": [dataclasses.asdict(c) for c in results]}, indent=2))
        except LabError as exc:
            row = ScreenRow(name, run_id, (), str(exc))
        rows.append(row)
    return rows
