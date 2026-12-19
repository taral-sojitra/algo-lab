from datetime import date
from pathlib import Path
import pytest
from lab.config import load_config
from lab.errors import LabError
from lab.paths import ProjectPaths

CONFIG = Path(__file__).parents[1] / "config" / "lab.toml"


def test_default_config_loads_pinned_values():
    cfg = load_config(CONFIG)
    assert cfg.run.capital_inr == 1_000_000
    assert cfg.run.holdout_start == date(2023, 1, 1)
    assert cfg.data.max_days_per_request == 2000
    assert cfg.data.requests_per_second == 3
    assert cfg.costs.stt_sell_rate == 0.00001
    assert cfg.costs.verified is False
    assert cfg.tax.ltcg_exemption_inr_per_fy == 125_000
    assert cfg.tax.interest_tax_rate == 0.312
    assert [i.symbol for i in cfg.instruments] == [
        "NSE:NIFTY 50", "NSE:NIFTYBEES", "NSE:NIFTY BANK", "NSE:NIFTY NEXT 50"]
    assert len(cfg.sha256) == 64


def test_instrument_lookup_lists_known_symbols_on_miss():
    cfg = load_config(CONFIG)
    assert cfg.instrument("NSE:NIFTYBEES").kind == "etf"
    with pytest.raises(LabError, match="NSE:NIFTY 50"):
        cfg.instrument("NSE:RELIANCE")


def test_missing_key_is_named(tmp_path):
    p = tmp_path / "lab.toml"
    p.write_text(CONFIG.read_text().replace("capital_inr = 1000000\n", ""))
    with pytest.raises(LabError, match=r"run\.capital_inr"):
        load_config(p)


def test_missing_file_is_named(tmp_path):
    with pytest.raises(LabError, match="lab.toml"):
        load_config(tmp_path / "lab.toml")


def test_paths(tmp_path, monkeypatch):
    monkeypatch.setenv("LAB_SESSION_FILE", str(tmp_path / "s.json"))
    p = ProjectPaths(tmp_path)
    assert p.candles_dir("synthetic") == tmp_path / "data" / "synthetic"
    assert p.trials_db == tmp_path / "runs" / "trials.sqlite"
    assert p.session_file == tmp_path / "s.json"
