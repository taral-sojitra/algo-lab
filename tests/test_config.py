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


def test_accepted_dates_are_optional_dates(tmp_path):
    cfg = load_config(CONFIG)
    assert cfg.instrument("NSE:NIFTY BANK").accepted_dates == ()
    p = tmp_path / "lab.toml"
    block = '[[instruments]]\nsymbol = "NSE:NIFTY 50"\n'
    p.write_text(CONFIG.read_text().replace(block, block + "accepted_dates = [2009-05-18]\n"))
    assert load_config(p).instrument("NSE:NIFTY 50").accepted_dates == (date(2009, 5, 18),)
    p.write_text(CONFIG.read_text().replace(block, block + 'accepted_dates = ["18 May"]\n'))
    with pytest.raises(LabError, match="accepted_dates"):
        load_config(p)


def test_misspelt_key_is_refused(tmp_path):
    p = tmp_path / "lab.toml"
    p.write_text(CONFIG.read_text().replace("verified = false", "verifed = true", 1))
    with pytest.raises(LabError, match=r"costs\.verifed"):
        load_config(p)


def test_checks_section_is_optional_with_defaults():
    cfg = load_config(CONFIG)
    c = cfg.checks
    assert (c.random_runs, c.neighbour_step, c.reshuffles, c.block_months, c.seed, c.base_share) == (1000, 0.2, 2000, 6, 7, 0.95)
    assert all(i.test_from is None for i in cfg.instruments)


def test_checks_section_and_test_from_are_read(tmp_path):
    p = tmp_path / "lab.toml"
    text = CONFIG.read_text().replace('symbol = "NSE:NIFTY BANK"\n', 'symbol = "NSE:NIFTY BANK"\ntest_from = 2011-01-03\n')
    p.write_text(text + "\n[checks]\nrandom_runs = 50\nbase_share = 0.9\n")
    cfg = load_config(p)
    assert cfg.checks.random_runs == 50 and cfg.checks.base_share == 0.9 and cfg.checks.seed == 7
    assert cfg.instrument("NSE:NIFTY BANK").test_from == date(2011, 1, 3)


@pytest.mark.parametrize("line, key", [("random_runs = 0", "random_runs"), ("base_share = 1.0", "base_share"),
                                       ("neighbour_step = 0", "neighbour_step"), ("randm_runs = 5", "randm_runs")])
def test_bad_checks_values_are_named(tmp_path, line, key):
    p = tmp_path / "lab.toml"
    p.write_text(CONFIG.read_text() + f"\n[checks]\n{line}\n")
    with pytest.raises(LabError, match=rf"checks\.{key}"):
        load_config(p)


def test_test_from_must_be_a_date(tmp_path):
    p = tmp_path / "lab.toml"
    p.write_text(CONFIG.read_text().replace('symbol = "NSE:NIFTY BANK"\n', 'symbol = "NSE:NIFTY BANK"\ntest_from = "2011"\n'))
    with pytest.raises(LabError, match="test_from"):
        load_config(p)


@pytest.mark.parametrize("line, key", [("random_runs = 1000.0", "random_runs"), ("block_months = 6.0", "block_months"),
                                       ("seed = -1", "seed"), ('seed = "7"', "seed"), ('base_share = "0.9"', "base_share")])
def test_wrongly_typed_checks_values_are_named(tmp_path, line, key):
    p = tmp_path / "lab.toml"
    p.write_text(CONFIG.read_text() + f"\n[checks]\n{line}\n")
    with pytest.raises(LabError, match=rf"checks\.{key}"):
        load_config(p)
