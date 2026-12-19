import json
import re
from datetime import date
import pytest
from lab.config import load_config
from lab.data.store import Store
from lab.data.synthetic import make_synthetic
from lab.results.artifacts import load_run, save_run
from lab.results.report import EXPLANATIONS, build_report
from lab.run import RunSpec, run_backtest
from tests.helpers import CONFIG


@pytest.fixture
def stored(tmp_path):
    cfg = load_config(CONFIG)
    s = Store(tmp_path / "data")
    s.write("NSE:NIFTY 50", make_synthetic(date(2018, 1, 1), date(2022, 12, 30), seed=5))
    o = run_backtest(RunSpec("trend_filter", {}, "NSE:NIFTY 50", "synthetic"), cfg, s)
    return save_run(o, "rid", tmp_path / "runs", variants_tried=3, runs_total=4, unlocks=1,
                    code_version="unknown", cfg=cfg)


def test_every_metric_has_its_explanation(stored):
    html = build_report(load_run(stored))
    assert len(EXPLANATIONS) == 18 and all(0 < len(v) < 140 for v in EXPLANATIONS.values())
    assert all(text in html for text in EXPLANATIONS.values())
    assert "Buy and hold" in html and "3 variants of trend_filter tried" in html


def test_synthetic_banner_only_for_synthetic_data(stored):
    assert "Synthetic data" in build_report(load_run(stored))
    meta = json.loads((stored / "result.json").read_text())
    meta["data_source"] = "kite"
    (stored / "result.json").write_text(json.dumps(meta))
    assert "Synthetic data" not in build_report(load_run(stored))


def test_unverified_rates_banner_and_self_contained(stored):
    html = build_report(load_run(stored))
    assert "not yet verified" in html and "<script" in html
    assert not re.findall(r"<script[^>]*\ssrc=", html)   # nothing is loaded from a CDN


def test_tax_method_and_omissions_are_stated(stored):
    html = build_report(load_run(stored))
    assert "paid each April for the year before" in html and "Not modelled: surcharge" in html
    assert "31.2%" in html                                   # cash interest taxed at the configured slab rate


def test_data_problems_get_a_banner(stored):
    meta = json.loads((stored / "result.json").read_text())
    assert "Data checks found" not in build_report(load_run(stored))
    meta["data_issues"] = {"jump": 2}
    meta["data_issue_examples"] = ["2019-06-03 jump opened +20.0% from the previous close"]
    (stored / "result.json").write_text(json.dumps(meta))
    html = build_report(load_run(stored))
    assert "Data checks found 2 problems" in html and "2019-06-03" in html
