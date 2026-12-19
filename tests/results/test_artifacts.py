from datetime import date, datetime
import pytest
from lab.config import load_config
from lab.data.store import Store
from lab.data.synthetic import make_synthetic
from lab.errors import LabError
from lab.results.artifacts import load_run, save_run, trial_record_from
from lab.run import RunSpec, run_backtest
from tests.helpers import CONFIG


def test_save_and_load_round_trip(tmp_path):
    cfg = load_config(CONFIG)
    s = Store(tmp_path / "data")
    s.write("NSE:NIFTY 50", make_synthetic(date(2018, 1, 1), date(2022, 12, 30), seed=5))
    o = run_backtest(RunSpec("trend_filter", {}, "NSE:NIFTY 50", "synthetic"), cfg, s)
    d = save_run(o, "rid", tmp_path / "runs", variants_tried=2, runs_total=3, unlocks=0,
                 code_version="unknown", cfg=cfg)
    st = load_run(d)
    assert st.meta["variants_tried"] == 2 and st.meta["data_source"] == "synthetic"
    assert st.meta["costs_verified"] is False
    assert list(st.equity.columns) == ["date", "strategy", "benchmark", "strategy_units"]
    assert st.equity["strategy"].tolist() == pytest.approx(o.strategy.equity["equity"].tolist())
    rec = trial_record_from(o, "rid", datetime(2026, 12, 19), "unknown", cfg.sha256, str(d / "report.html"))
    assert rec.params == {"sma_days": 200} and isinstance(rec.metrics["start"], str)
    with pytest.raises(LabError, match="nope"):
        load_run(tmp_path / "runs" / "nope")
