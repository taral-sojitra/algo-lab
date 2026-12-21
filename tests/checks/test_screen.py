from datetime import date, datetime
import json
from lab.checks.screen import screen
from lab.results.trials import TrialRegister
from lab.strategy.registry import BATCH_1, STRATEGIES
from tests.test_record import small_project


def test_batch_1_is_the_registered_list():
    assert BATCH_1 == ("sma_cross", "tsmom", "macd", "rsi2", "bollinger", "ibs", "down_days", "new_low",
                       "turn_of_month", "sell_in_may", "engulfing", "hammer", "morning_star", "three_soldiers",
                       "inside_bar")
    assert all(name in STRATEGIES for name in BATCH_1)
    assert {n for n in BATCH_1 if getattr(STRATEGIES[n], "uses_range", False)} == {
        "ibs", "engulfing", "hammer", "morning_star", "three_soldiers", "inside_bar"}


def test_screen_records_every_strategy_and_saves_results(tmp_path):
    paths, cfg = small_project(tmp_path)
    rows = screen(("tsmom", "turn_of_month"), "NSE:NIFTY 50", "synthetic", date(2017, 1, 2), None, cfg, paths,
                  datetime(2026, 12, 21, 11))
    assert [r.strategy for r in rows] == ["tsmom", "turn_of_month"]
    assert all(len(r.results) == 5 and r.error is None for r in rows)
    assert [c.number for c in rows[0].results] == [1, 3, 4, 5, 6]
    assert len(TrialRegister(paths.trials_db).list_runs()) == 2
    saved = json.loads((paths.runs_dir / rows[0].run_id / "screen.json").read_text())
    assert saved["survived"] == rows[0].survived and len(saved["results"]) == 5


def test_screen_keeps_going_after_an_error(tmp_path):
    paths, cfg = small_project(tmp_path)
    rows = screen(("tsmom", "turn_of_month"), "NSE:NIFTY 50", "synthetic", date(2023, 6, 1), None, cfg, paths,
                  datetime(2026, 12, 21, 12))
    assert [r.strategy for r in rows] == ["tsmom", "turn_of_month"]
    assert all(r.error and "hold-out" in r.error and not r.survived for r in rows)


def test_a_row_that_fails_after_recording_keeps_its_run_id(tmp_path, monkeypatch):
    from lab.errors import LabError
    paths, cfg = small_project(tmp_path)
    def boom(*a, **k):
        raise LabError("costs check failed")
    monkeypatch.setattr("lab.checks.screen.check_costs_doubled", boom)
    rows = screen(("tsmom",), "NSE:NIFTY 50", "synthetic", date(2017, 1, 2), None, cfg, paths, datetime(2026, 12, 21, 13))
    assert rows[0].error == "costs check failed" and rows[0].run_id is not None
